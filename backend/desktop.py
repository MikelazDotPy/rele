"""One private WebKit view. No web server or remote navigation."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gio, GLib, Gtk, WebKit2

from . import FRONTEND, LAUNCHER
from .catalog import Catalog
from .interface import document

APP = "local.rele.Manager"


def install():
    folder = Path(GLib.get_user_data_dir()) / "applications"
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / (APP + ".desktop")
    exe = str(LAUNCHER).replace("%", "%%").replace('"', '\\"')
    file.write_text(f"""[Desktop Entry]
Type=Application
Name=Реле
Comment=Управление проектами, службами и контейнерами
Exec="{exe}"
Icon={FRONTEND}/icon.svg
Terminal=false
Categories=System;Monitor;
StartupWMClass={APP}
Keywords=Rele;systemd;Docker;Проекты;
""")
    print(file)


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Реле")
        self.set_default_size(1200, 780)
        self.set_size_request(740, 490)
        self.set_icon_from_file(str(FRONTEND / "icon.svg"))
        self.catalog = Catalog()
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.closed = False
        manager = WebKit2.UserContentManager()
        manager.register_script_message_handler("rele")
        manager.connect("script-message-received::rele", self.message)
        self.view = WebKit2.WebView(user_content_manager=manager,
                                    web_context=WebKit2.WebContext.new_ephemeral())
        self.view.connect("context-menu", lambda *_: True)
        self.view.connect("decide-policy", self.policy)
        self.view.get_settings().set_enable_page_cache(False)
        self.view.get_settings().set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
        self.add(self.view)
        self.connect("destroy", self.shutdown)
        self.view.load_html(document(), None)
        self.show_all()

    def policy(self, view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri()
            if uri == "about:blank":
                return False
        elif kind != WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            return False
        decision.ignore()
        return True

    def shutdown(self, *_):
        self.closed = True
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.catalog.engine.close()

    def message(self, manager, result):
        msg = json.loads(result.get_js_value().to_string())
        token = int(msg["id"])
        if msg["method"] == "folder":
            dlg = Gtk.FileChooserDialog(title="Папка проекта", transient_for=self,
                                        action=Gtk.FileChooserAction.SELECT_FOLDER)
            dlg.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Выбрать", Gtk.ResponseType.OK)
            path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
            dlg.destroy()
            self.reply(token, path, None)
            return
        future = self.pool.submit(self.catalog.request, msg["method"], msg["params"])

        def done(f):
            try:
                value = f.result()
                GLib.idle_add(self.reply, token, value, None)
            except Exception as e:
                GLib.idle_add(self.reply, token, None, str(e))
        future.add_done_callback(done)

    def reply(self, token, value, error):
        if not self.closed:
            payload = json.dumps([token, value, error])
            self.view.evaluate_javascript(f"window.receive(...{payload})", -1, None, None, None)
        return False


def launch():
    GLib.set_prgname(APP)
    GLib.set_application_name("Реле")
    app = Gtk.Application(application_id=APP, flags=Gio.ApplicationFlags.FLAGS_NONE)

    def activate(application):
        win = application.get_active_window() or Window(application)
        win.present()
    def close_window(*_):
        window = app.get_active_window()
        if window:
            window.close()

    quit_action = Gio.SimpleAction.new("quit", None)
    quit_action.connect("activate", close_window)
    app.add_action(quit_action)
    app.set_accels_for_action("app.quit", ["<Primary>q", "<Primary>w"])
    app.connect("activate", activate)
    app.run([])
