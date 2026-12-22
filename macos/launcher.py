"""Reprint's Dock app. The browser is a view onto one local server."""

import errno
import os
from pathlib import Path
import sys
import traceback
from threading import Thread

import AppKit as cocoa
from Foundation import NSObject, NSURL

from app import ReprintServer
import jobs


class ReprintDelegate(NSObject):
    def setupMenu(self):
        menu = cocoa.NSMenu.alloc().init()
        item = menu.addItemWithTitle_action_keyEquivalent_("Reprint", None, "")
        actions = cocoa.NSMenu.alloc().initWithTitle_("Reprint")
        item.setSubmenu_(actions)
        actions.addItemWithTitle_action_keyEquivalent_(
            "Open Reprint in Browser", "openBrowser:", "o"
        ).setTarget_(self)
        actions.addItemWithTitle_action_keyEquivalent_(
            "Third-Party Notices", "showNotices:", ""
        ).setTarget_(self)
        actions.addItem_(cocoa.NSMenuItem.separatorItem())
        actions.addItemWithTitle_action_keyEquivalent_(
            "Quit Reprint", "terminate:", "q"
        )
        cocoa.NSApp.setMainMenu_(menu)

    def applicationDidFinishLaunching_(self, notification):
        if "--smoke-test" not in sys.argv:
            self.openBrowser_(None)

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        self.openBrowser_(None)
        return True

    def openBrowser_(self, sender):
        cocoa.NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(self.url))

    def showNotices_(self, sender):
        directory = Path(sys._MEIPASS, "Notices").resolve()
        cocoa.NSWorkspace.sharedWorkspace().openURL_(
            NSURL.fileURLWithPath_(str(directory))
        )

    def applicationWillTerminate_(self, notification):
        # AppKit can exit directly without returning from NSApplication.run().
        self.server.shutdown()
        self.server.server_close()

    def applicationShouldTerminate_(self, app):
        if self.server.exporting():
            alert = cocoa.NSAlert.alloc().init()
            alert.setMessageText_("An export is running")
            alert.setInformativeText_(
                "Quitting Reprint will cancel the current export."
            )
            alert.addButtonWithTitle_("Keep Exporting")
            alert.addButtonWithTitle_("Cancel Export and Quit")
            if alert.runModal() == cocoa.NSAlertFirstButtonReturn:
                return cocoa.NSTerminateCancel
        return cocoa.NSTerminateNow


def listen():
    try:
        return ReprintServer(8765, jobs)
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
        return ReprintServer(0, jobs)


def main():
    # Never rely on the user's shell, developer tools or Homebrew.
    os.environ["PATH"] = f"{sys._MEIPASS}/tools:/usr/bin:/bin:/usr/sbin:/sbin"
    app = cocoa.NSApplication.sharedApplication()
    delegate = ReprintDelegate.alloc().init()
    app.setDelegate_(delegate)
    delegate.setupMenu()
    with listen() as server:
        delegate.server = server
        delegate.url = f"http://127.0.0.1:{server.server_port}/"
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            if "--smoke-test" in sys.argv:
                from smoke import check

                app.finishLaunching()
                menu = app.mainMenu().itemAtIndex_(0).submenu()
                assert menu.itemWithTitle_("Open Reprint in Browser")
                assert menu.itemWithTitle_("Quit Reprint")
                check(delegate.url)
                assert delegate.applicationShouldTerminate_(app) == cocoa.NSTerminateNow
                delegate.applicationWillTerminate_(None)
            else:
                app.run()
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        if "--smoke-test" not in sys.argv:
            raise
        os.write(2, traceback.format_exc().encode())
        sys.exit(1)
