package dev.commander.guest;

import android.app.Activity;
import android.view.Display;
import android.view.WindowManager;

/** Many phones run apps at 60 Hz unless these ask for more. */
final class FastScreen {
    /** The fastest mode at the current resolution while the picture is shown, the system's own choice otherwise. */
    static void use(Activity activity, boolean on) {
        WindowManager.LayoutParams window = activity.getWindow().getAttributes();
        window.preferredDisplayModeId = 0;
        if (on) {
            Display display = activity.getWindowManager().getDefaultDisplay();
            Display.Mode best = display.getMode();
            for (Display.Mode mode : display.getSupportedModes()) {
                if (mode.getPhysicalWidth() == best.getPhysicalWidth() && mode.getPhysicalHeight() == best.getPhysicalHeight()
                        && mode.getRefreshRate() > best.getRefreshRate()) best = mode;
            }
            window.preferredDisplayModeId = best.getModeId();
        }
        activity.getWindow().setAttributes(window);
    }
}
