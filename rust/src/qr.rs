//! Just enough of the QR code standard (ISO 18004) to show a pairing link: byte mode, level L, up to version 6.

/// Per version: data bytes, correction bytes per block, blocks.
const VERSIONS: [(usize, usize, usize); 6] = [(19, 7, 1), (34, 10, 1), (55, 15, 1), (80, 20, 1), (108, 26, 1), (136, 18, 2)];
/// "Level L, mask 0", with its own error correction.
const FORMAT: u32 = 0x77C4;

/// Multiplication in the field the standard's Reed-Solomon code uses.
fn multiply(a: u8, mut b: u8) -> u8 {
    let (mut a, mut result) = (a as u16, 0u16);
    while b > 0 {
        if b & 1 == 1 {
            result ^= a;
        }
        a <<= 1;
        if a & 0x100 != 0 {
            a ^= 0x11D;
        }
        b >>= 1;
    }
    result as u8
}

fn correction(data: &[u8], count: usize) -> Vec<u8> {
    let (mut generator, mut root) = (vec![1u8], 1);
    for _ in 0..count {
        let mut next = generator.clone();
        next.push(0);
        for (i, &g) in generator.iter().enumerate() {
            next[i + 1] ^= multiply(g, root);
        }
        generator = next;
        root = multiply(root, 2);
    }
    let mut remainder = vec![0u8; count];
    for &byte in data {
        let factor = byte ^ remainder.remove(0);
        remainder.push(0);
        for (r, &g) in remainder.iter_mut().zip(&generator[1..]) {
            *r ^= multiply(g, factor);
        }
    }
    remainder
}

struct Grid {
    size: i32,
    cells: Vec<Option<bool>>, // None: free for data
}

impl Grid {
    fn put(&mut self, x: i32, y: i32, dark: bool) {
        if (0..self.size).contains(&x) && (0..self.size).contains(&y) {
            self.cells[(y * self.size + x) as usize] = Some(dark);
        }
    }
}

/// The code as rows of booleans, true for dark. None if the text is too long.
pub fn matrix(text: &str) -> Option<Vec<Vec<bool>>> {
    let data = text.as_bytes();
    let version = VERSIONS.iter().position(|v| data.len() + 2 <= v.0)?;
    let (length, checks, blocks) = VERSIONS[version];
    // Byte mode, the length, the bytes and the terminator fill whole bytes; the rest is padding.
    let mut words = vec![0x40 | (data.len() >> 4) as u8];
    let mut rest = data.len() as u8;
    for &byte in data {
        words.push(rest << 4 | byte >> 4);
        rest = byte;
    }
    words.push(rest << 4);
    words.extend([0xEC, 0x11].iter().cycle().take(length - words.len()));
    let parts: Vec<&[u8]> = words.chunks(length / blocks).collect();
    let checked: Vec<Vec<u8>> = parts.iter().map(|part| correction(part, checks)).collect();
    let mut stream = Vec::new();
    for i in 0..length / blocks {
        stream.extend(parts.iter().map(|part| part[i]));
    }
    for i in 0..checks {
        stream.extend(checked.iter().map(|part| part[i]));
    }

    let size = 21 + 4 * version as i32;
    let mut grid = Grid { size, cells: vec![None; (size * size) as usize] };
    for (cx, cy) in [(3, 3), (size - 4, 3), (3, size - 4)] { // finders and their light surround
        for dy in -4..5i32 {
            for dx in -4..5i32 {
                grid.put(cx + dx, cy + dy, ![2, 4].contains(&dx.abs().max(dy.abs())));
            }
        }
    }
    for i in 8..size - 8 { // timing
        grid.put(i, 6, i % 2 == 0);
        grid.put(6, i, i % 2 == 0);
    }
    if version > 0 { // alignment
        for dy in -2..3i32 {
            for dx in -2..3i32 {
                grid.put(size - 7 + dx, size - 7 + dy, dx.abs().max(dy.abs()) != 1);
            }
        }
    }
    // The format bits, twice, and the module that is always dark.
    let first = (0..6).map(|i| (8, i)).chain([(8, 7), (8, 8), (7, 8)]).chain((9..15).map(|i| (14 - i, 8)));
    let second = (0..8).map(|i| (size - 1 - i, 8)).chain((8..15).map(|i| (8, size - 15 + i)));
    for (i, (x, y)) in first.enumerate().chain(second.enumerate()) {
        grid.put(x, y, FORMAT >> i & 1 == 1);
    }
    grid.put(8, size - 8, true);

    // Data runs up and down in two-column strips from the right, skipping the timing column.
    let mut bits = stream.iter().flat_map(|byte| (0..8).rev().map(move |shift| byte >> shift & 1 == 1));
    for right in (8..size).rev().step_by(2).chain([5, 3, 1]) {
        let upward = (right + 1) & 2 == 0;
        for row in 0..size {
            let y = if upward { size - 1 - row } else { row };
            for x in [right, right - 1] {
                let cell = &mut grid.cells[(y * size + x) as usize];
                if cell.is_none() {
                    // shortcut: always mask 0, which scanners read; score all eight if one ever fails.
                    *cell = Some(bits.next().unwrap_or(false) ^ ((x + y) % 2 == 0));
                }
            }
        }
    }
    Some(grid.cells.chunks(size as usize).map(|row| row.iter().map(|cell| *cell == Some(true)).collect()).collect())
}

pub fn svg(text: &str) -> Option<String> {
    let rows = matrix(text)?;
    let size = rows.len() + 8; // the standard asks for a light margin of four modules
    let mut path = String::new();
    for (y, row) in rows.iter().enumerate() {
        for x in (0..row.len()).filter(|&x| row[x]) {
            path += &format!("M{} {}h1v1h-1z", x + 4, y + 4);
        }
    }
    Some(format!(
        "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 {size} {size}\" shape-rendering=\"crispEdges\">\
         <rect width=\"{size}\" height=\"{size}\" fill=\"#fff\"/><path d=\"{path}\"/></svg>"
    ))
}

#[cfg(test)]
mod tests {
    #[test]
    fn draws_what_a_scanner_has_read() {
        // The same drawing and hash as in test.py, where a real QR reader (zxing-cpp) read it back.
        let link = format!("https://192.168.1.40:8080/#pin=012345&fp={}", "AB".repeat(32));
        let drawn: String = super::matrix(&link).unwrap().iter().flatten().map(|&dark| if dark { '1' } else { '0' }).collect();
        assert_eq!(crate::system::sha256(drawn.as_bytes()), "bcdd1ced9ab1a79c0ee60cf3410604a6a52cff25b53e5ee294dcdbbba6931af4");
        assert!(super::matrix(&"x".repeat(135)).is_none());
    }
}
