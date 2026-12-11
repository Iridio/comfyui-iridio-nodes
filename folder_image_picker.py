import asyncio
import sys
import threading

from .folder_image_files import resolve_folder, remember_picked_folder

_dialog_lock = threading.Lock()


def center_origin(visible, size):
    x, y, width, height = visible
    return (x + max(0, (width - size[0]) / 2),
            y + max(0, (height - size[1]) / 2))


async def mac_folder_dialog(start):
    if threading.current_thread() is not threading.main_thread():
        return {'unavailable': True}
    try:
        import AppKit as kit
        import objc
    except (ImportError, OSError):
        return {'unavailable': True}

    app = kit.NSApplication.sharedApplication()
    screens = kit.NSScreen.screens()
    if not screens:
        return {'unavailable': True}
    pointer = kit.NSEvent.mouseLocation()
    screen = next((s for s in screens if kit.NSPointInRect(pointer, s.frame())), screens[0])
    panel = kit.NSOpenPanel.openPanel()
    panel.setCanChooseDirectories_(True)
    panel.setCanChooseFiles_(False)
    panel.setAllowsMultipleSelection_(False)
    panel.setCanCreateDirectories_(False)
    panel.setPrompt_('Choose')
    panel.setMessage_('Choose an image folder')
    if start:
        panel.setDirectoryURL_(kit.NSURL.fileURLWithPath_isDirectory_(start, True))
    answer = asyncio.get_running_loop().create_future()

    def completed(code):
        if not answer.done():
            answer.set_result(code)

    try:
        if app.activationPolicy() == kit.NSApplicationActivationPolicyProhibited:
            app.setActivationPolicy_(kit.NSApplicationActivationPolicyAccessory)
        app.activateIgnoringOtherApps_(True)
        panel.beginWithCompletionHandler_(completed)
        # ComfyUI owns the main loop. Dispatch bounded batches of AppKit events
        # and yield to HTTP and websocket clients between batches.
        positioned = False
        while not answer.done():
            with objc.autorelease_pool():
                # Deliver XPC replies from the system file panel even without input.
                kit.NSRunLoop.currentRunLoop().runMode_beforeDate_(
                    kit.NSDefaultRunLoopMode, kit.NSDate.dateWithTimeIntervalSinceNow_(0.001))
                for _ in range(32):
                    event = app.nextEventMatchingMask_untilDate_inMode_dequeue_(
                        kit.NSEventMaskAny, kit.NSDate.distantPast(), kit.NSDefaultRunLoopMode, True)
                    if event is None:
                        break
                    app.sendEvent_(event)
                if not positioned and panel.isVisible():
                    frame = screen.visibleFrame()
                    size = tuple(min(a, b) for a, b in zip(panel.frame().size, frame.size))
                    origin = center_origin((*frame.origin, *frame.size), size)
                    panel.setFrame_display_((origin, size), True)
                    panel.makeKeyAndOrderFront_(None)
                    positioned = True
                app.updateWindows()
            await asyncio.sleep(0.016)
        if answer.result() == kit.NSModalResponseOK and panel.URL():
            return {'path': str(panel.URL().path())}
        return {'cancelled': True}
    finally:
        if not answer.done():
            panel.cancel_(None)


async def native_folder_dialog(start):
    if sys.platform == 'darwin':
        return await mac_folder_dialog(start)
    return await asyncio.to_thread(tk_folder_dialog, start)


def tk_folder_dialog(start):
    try:
        import tkinter as tk
        from tkinter import filedialog
    except (ImportError, OSError):
        return {'unavailable': True}

    try:
        root = tk.Tk()
        try:
            root.withdraw()
            selected = filedialog.askdirectory(
                parent=root, title='Choose an image folder', mustexist=True,
                initialdir=start or None,
            )
        finally:
            root.destroy()
    except (tk.TclError, RuntimeError, OSError):
        return {'unavailable': True}
    return {'path': selected} if selected else {'cancelled': True}


async def pick_folder(start=''):
    if not _dialog_lock.acquire(blocking=False):
        return {'busy': True}
    try:
        try:
            start = str(await asyncio.to_thread(resolve_folder, start)) if start else ''
        except (OSError, ValueError):
            start = ''
        result = await native_folder_dialog(start)
        if 'path' in result:
            # Only the OS dialog's result can grant a new root; request paths never do.
            return {'path': await asyncio.to_thread(remember_picked_folder, result['path'])}
        return result
    finally:
        _dialog_lock.release()
