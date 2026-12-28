"""Just enough of the QR code standard (ISO 18004) to show a pairing link: byte mode, level L, up to version 6."""

# Per version: data bytes, correction bytes per block, blocks.
VERSIONS = [(19, 7, 1), (34, 10, 1), (55, 15, 1), (80, 20, 1), (108, 26, 1), (136, 18, 2)]
FORMAT = 0x77C4  # "level L, mask 0", with its own error correction


def _multiply(a, b):
    """Multiplication in the field the standard's Reed-Solomon code uses."""
    result = 0
    while b:
        if b & 1:
            result ^= a
        a <<= 1
        if a & 0x100:
            a ^= 0x11D
        b >>= 1
    return result


def _correction(data, count):
    generator, root = [1], 1
    for _ in range(count):
        generator = [a ^ _multiply(b, root) for a, b in zip(generator + [0], [0] + generator)]
        root = _multiply(root, 2)
    remainder = [0] * count
    for byte in data:
        factor = byte ^ remainder.pop(0)
        remainder.append(0)
        remainder = [r ^ _multiply(g, factor) for r, g in zip(remainder, generator[1:])]
    return remainder


def matrix(text):
    """The code as rows of booleans, True for dark."""
    data = text.encode()
    for version, (length, checks, blocks) in enumerate(VERSIONS, 1):
        if len(data) <= length - 2:
            break
    else:
        raise ValueError("too long for this QR code")
    # Byte mode, the length, the bytes and the terminator fill whole bytes; the rest is padding.
    bits = f"0100{len(data):08b}" + "".join(f"{byte:08b}" for byte in data) + "0000"
    words = ([int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)] + [0xEC, 0x11] * length)[:length]
    parts = [words[i * length // blocks:(i + 1) * length // blocks] for i in range(blocks)]
    checked = [_correction(part, checks) for part in parts]
    stream = [byte for group in (parts, checked) for column in zip(*group) for byte in column]

    size = 17 + 4 * version
    grid = [[None] * size for _ in range(size)]  # None: free for data

    def put(x, y, dark):
        if 0 <= x < size and 0 <= y < size:
            grid[y][x] = bool(dark)

    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):  # finders and their light surround
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                put(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in (2, 4))
    for i in range(8, size - 8):  # timing
        put(i, 6, i % 2 == 0)
        put(6, i, i % 2 == 0)
    if version > 1:  # alignment
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                put(size - 7 + dx, size - 7 + dy, max(abs(dx), abs(dy)) != 1)
    # The format bits, twice, and the module that is always dark.
    first = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)]
    second = [(size - 1 - i, 8) for i in range(8)] + [(8, size - 15 + i) for i in range(8, 15)]
    for copy in (first, second):
        for i, (x, y) in enumerate(copy):
            put(x, y, FORMAT >> i & 1)
    put(8, size - 8, True)

    # Data runs up and down in two-column strips from the right, skipping the timing column.
    queue = (byte >> shift & 1 for byte in stream for shift in range(7, -1, -1))
    for right in [*range(size - 1, 6, -2), 5, 3, 1]:
        upward = (right + 1) & 2 == 0
        for row in range(size):
            y = size - 1 - row if upward else row
            for x in (right, right - 1):
                if grid[y][x] is None:
                    # shortcut: always mask 0, which scanners read; score all eight if one ever fails.
                    grid[y][x] = bool(next(queue, 0) ^ ((x + y) % 2 == 0))
    return grid


def svg(text):
    rows = matrix(text)
    size = len(rows) + 8  # the standard asks for a light margin of four modules
    path = "".join(f"M{x + 4} {y + 4}h1v1h-1z" for y, row in enumerate(rows) for x, dark in enumerate(row) if dark)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
            f'<rect width="{size}" height="{size}" fill="#fff"/><path d="{path}"/></svg>')
