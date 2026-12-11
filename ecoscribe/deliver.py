"""Put the transcript into whatever window has focus right now: clipboard + paste, the previous
clipboard text restored afterwards (per platform: ecoscribe/platform/windows/deliver.py,
ecoscribe/platform/macos/deliver.py, ecoscribe/platform/linux/deliver.py)."""
import sys

if sys.platform == "darwin":  # NSPasteboard + Cmd+V
    from .platform.macos.deliver import (ClipboardBusy, DeliveryResult, copy_selection, deliver,  # noqa: F401
                                         foreground_exe,
                                         foreground_window, get_clipboard_text, press_enter, press_tab,
                                         set_clipboard_files, set_clipboard_text, undo_paste)
elif sys.platform.startswith("linux"):  # wl-copy + Ctrl+V from Ecoscribe's own virtual keyboard
    from .platform.linux.deliver import (ClipboardBusy, DeliveryResult, copy_selection, deliver,  # noqa: F401
                                         foreground_exe, foreground_window, get_clipboard_text, press_enter,
                                         press_tab, set_clipboard_files, set_clipboard_text, undo_paste)
else:  # clipboard + Ctrl+V, kept out of clipboard history
    from .platform.windows.deliver import (ClipboardBusy, DeliveryResult, copy_selection,  # noqa: F401
                                           deliver, foreground_exe, foreground_window, get_clipboard_text,
                                           press_enter, press_tab, set_clipboard_files, set_clipboard_text,
                                           undo_paste)
