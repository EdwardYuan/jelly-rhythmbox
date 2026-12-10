import json
import threading
import uuid
from functools import partial
from pathlib import Path
from urllib.parse import quote, unquote

from gi.repository import GLib, GObject, Gtk, Peas, RB

from jellyfin_client import JellyfinClient, JellyfinError, server_url


ENTRY_TYPE = "jellyfin-audio"
URI_PREFIX = "jellyfin-audio://track/"


def settings_path():
    return Path(GLib.get_user_config_dir()) / "rhythmbox" / "jellyfin.json"


def read_settings():
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
        return {key: value for key, value in data.items() if isinstance(value, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def fetch_items(operation, cancelled, completed):
    if cancelled.is_set():
        return
    try:
        items = list(operation(cancelled.is_set))
        error = None
    except JellyfinError as exc:
        items, error = [], str(exc)
    if not cancelled.is_set():
        GLib.idle_add(completed, cancelled, items, error)


def start_request(operation, completed):
    cancelled = threading.Event()
    threading.Thread(target=fetch_items, args=(operation, cancelled, completed),
                     daemon=True).start()
    return cancelled


def initial_tracks(client, username, password, cancelled):
    client.login(username, password)
    return client.tracks(cancelled)


class JellyfinEntryType(RB.RhythmDBEntryType):
    client = None

    def do_get_playback_uri(self, entry):
        if self.client is None:
            return None
        location = entry.get_string(RB.RhythmDBPropType.LOCATION)
        item_id = location[len(URI_PREFIX):].partition("?")[0]
        return self.client.stream_url(unquote(item_id))

    def do_can_sync_metadata(self, entry):
        return False


class JellyfinSource(RB.Source):
    def __init__(self, shell, entry_type, plugin):
        super().__init__(name="Jellyfin", shell=shell, entry_type=entry_type, plugin=plugin)
        self.db = shell.props.db
        self.player = shell.props.shell_player
        self.entry_type = entry_type
        self.cancelled = None
        self.browse_request = None
        self.autoplay = False
        settings = read_settings()
        try:
            self.device_id = uuid.UUID(settings.get("device_id", "")).hex
        except ValueError:
            self.device_id = uuid.uuid4().hex

        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=12)
        self.add(layout)
        self.form = Gtk.Grid(column_spacing=8, row_spacing=6)
        layout.pack_start(self.form, False, False, 0)
        self.address = self._input(0, "服务器地址", settings.get("address", ""))
        self.address.set_placeholder_text("https://music.example.com/jellyfin")
        self.username = self._input(1, "用户名", settings.get("username", ""))
        self.password = self._input(2, "密码", "", visible=False)
        self.password.connect("activate", self._connect)
        self.connect_button = Gtk.Button(label="连接并加载音乐")
        self.connect_button.connect("clicked", self._connect)
        self.form.attach(self.connect_button, 1, 3, 1, 1)
        self.disconnect_button = Gtk.Button(label="断开连接")
        self.disconnect_button.set_sensitive(False)
        self.disconnect_button.connect("clicked", self._disconnect)
        self.form.attach(self.disconnect_button, 2, 3, 1, 1)
        self.status = Gtk.Label(label="填写服务器地址和 Jellyfin 账号。", xalign=0, wrap=True)
        layout.pack_start(self.status, False, False, 0)

        self.browse_bar = Gtk.Box(spacing=8, sensitive=False)
        layout.pack_start(self.browse_bar, False, False, 0)
        self.category = Gtk.ComboBoxText()
        for kind, label in (("all", "全部曲目"), ("playlists", "歌单"),
                            ("albums", "专辑"), ("artists", "艺人")):
            self.category.append(kind, label)
        self.category.set_active_id("all")
        self.category.connect("changed", self._category_changed)
        self.browse_bar.pack_start(self.category, False, False, 0)
        self.play_button = Gtk.Button(label="从头播放", sensitive=False)
        self.play_button.connect("clicked", self._play_first)
        self.browse_bar.pack_start(self.play_button, False, False, 0)

        pane = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, position=220)
        layout.pack_start(pane, True, True, 0)
        self.collections = Gtk.ListStore(str, str)
        self.collection_view = Gtk.TreeView(model=self.collections, headers_visible=False,
                                            search_column=0)
        self.collection_view.append_column(
            Gtk.TreeViewColumn("名称", Gtk.CellRendererText(), text=0)
        )
        self.collection_view.get_selection().connect("changed", self._collection_changed)
        self.collection_view.connect("row-activated", self._play_first)
        self.collection_panel = Gtk.ScrolledWindow()
        self.collection_panel.add(self.collection_view)
        pane.pack1(self.collection_panel, resize=False, shrink=False)

        self.view = RB.EntryView.new(self.db, self.player, False, False)
        for column in (RB.EntryViewColumn.TITLE, RB.EntryViewColumn.ARTIST,
                       RB.EntryViewColumn.ALBUM, RB.EntryViewColumn.DURATION):
            self.view.append_column(column, True)
        # Prepare the play order before Rhythmbox handles entry activation.
        self.view.connect("entry-activated", self._prepare_playback)
        pane.pack2(self.view, resize=True, shrink=False)
        self._show_tracks([])
        layout.show_all()
        self.collection_panel.set_no_show_all(True)
        self.collection_panel.hide()

    def _input(self, row, label, text, visible=True):
        entry = Gtk.Entry(text=text, visibility=visible, hexpand=True)
        caption = Gtk.Label(label=label, xalign=0)
        caption.set_mnemonic_widget(entry)
        self.form.attach(caption, 0, row, 1, 1)
        self.form.attach(entry, 1, row, 2, 1)
        return entry

    def do_get_entry_view(self):
        return self.view

    def do_can_pause(self):
        return True

    def do_try_playlist(self):
        return False  # The playback URI is an audio stream, not a playlist.

    def _show_tracks(self, tracks):
        self.model = RB.RhythmDBQueryModel.new_empty(self.db)
        occurrences = {}
        for track in tracks:
            item_id = track["Id"]
            repeat = occurrences.get(item_id, 0)
            occurrences[item_id] = repeat + 1
            entry = self._track_entry(track, repeat)
            if entry is not None:
                self.model.add_entry(entry, -1)
        self.db.commit()
        self.view.set_model(self.model)
        # Keep the current playlist's order while browsing elsewhere.
        playing = self.player.get_playing_entry()
        if playing is None or playing.get_entry_type() != self.entry_type:
            self.props.query_model = self.model
        self.play_button.set_sensitive(bool(tracks))

    def _prepare_playback(self, *_args):
        self.props.query_model = self.model

    def _play_first(self, *_args):
        if self.browse_request is not None:
            self.autoplay = True
            return
        path = Gtk.TreePath.new_first()
        entry = self.model.tree_path_to_entry(path) if self.model.iter_n_children(None) else None
        if entry is not None:
            self._prepare_playback()
            self.player.play_entry(entry, self)

    def _cancel_browse(self):
        if self.browse_request is not None:
            self.browse_request.set()
            self.browse_request = None
        self.autoplay = False

    def _category_changed(self, _widget):
        client = self.entry_type.client
        self._cancel_browse()
        self.collections.clear()
        if client is None:
            return
        kind = self.category.get_active_id()
        self.collection_panel.set_visible(kind != "all")
        self._show_tracks([])
        self.status.set_text("正在加载…")
        if kind == "all":
            self.browse_request = start_request(client.tracks, self._tracks_loaded)
        else:
            operation = partial(client.collections, kind)
            self.browse_request = start_request(operation, self._collections_loaded)

    def _collections_loaded(self, request, items, error):
        if request is not self.browse_request:
            return
        self.browse_request = None
        if error:
            self.status.set_text(error)
            return
        for item in items:
            name = item.get("Name")
            self.collections.append((name if isinstance(name, str) and name else "未命名",
                                     item["Id"]))
        self.status.set_text("选择左侧条目查看曲目，或双击从头播放。"
                             if items else "没有可显示的条目。")

    def _collection_changed(self, selection):
        model, row = selection.get_selected()
        client = self.entry_type.client
        if row is None or client is None:
            return
        self._cancel_browse()
        self._show_tracks([])
        self.status.set_text("正在加载曲目…")
        operation = partial(client.tracks, kind=self.category.get_active_id(),
                            item_id=model[row][1])
        self.browse_request = start_request(operation, self._tracks_loaded)

    def _tracks_loaded(self, request, tracks, error):
        if request is not self.browse_request:
            return
        autoplay = self.autoplay
        self._cancel_browse()
        if error:
            self.status.set_text(error)
            return
        self._show_tracks(tracks)
        self.status.set_text(self._track_status(tracks))
        if autoplay:
            self._play_first()

    @staticmethod
    def _track_status(tracks):
        return f"{len(tracks)} 首曲目。双击曲目播放。" if tracks else "没有可播放的音频曲目。"

    def _set_busy(self, busy):
        for widget in (self.address, self.username, self.password, self.connect_button):
            widget.set_sensitive(not busy)
        self.disconnect_button.set_sensitive(busy or self.entry_type.client is not None)
        self.browse_bar.set_sensitive(not busy and self.entry_type.client is not None)
        self.collection_view.set_sensitive(not busy)

    def _connect(self, _widget):
        if self.cancelled is not None:
            return
        username = self.username.get_text().strip()
        try:
            address = server_url(self.address.get_text())
            if not username:
                raise JellyfinError("请输入 Jellyfin 用户名。")
        except JellyfinError as exc:
            self.status.set_text(str(exc))
            return
        password = self.password.get_text()
        self.password.set_text("")
        self._cancel_browse()
        self._set_busy(True)
        self.status.set_text("正在连接 Jellyfin 并加载音乐…")
        client = JellyfinClient(address, self.device_id)
        self.cancelled = start_request(partial(initial_tracks, client, username, password),
                                       partial(self._loaded, client))

    def _loaded(self, client, cancelled, tracks, error):
        if cancelled is not self.cancelled:
            return
        self.cancelled = None
        if error:
            self._set_busy(False)
            self.status.set_text(error)
            return
        self._clear_tracks()
        self.entry_type.client = client
        self._show_tracks(tracks)
        self._set_busy(False)
        status = self._track_status(tracks)
        try:
            path = settings_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({
                "address": client.address,
                "username": self.username.get_text().strip(),
                "device_id": self.device_id,
            }), encoding="utf-8")
        except OSError:
            status += " 无法保存连接设置。"
        self.status.set_text(status)

    def _track_entry(self, track, repeat):
        location = URI_PREFIX + quote(track["Id"], safe="")
        if repeat:
            # RhythmDB models need distinct entries for repeated playlist positions.
            location += f"?repeat={repeat}"
        entry = self.db.entry_lookup_by_location(location)
        if entry is not None:
            return entry
        entry = RB.RhythmDBEntry.new(self.db, self.entry_type, location)
        if entry is None:
            return
        artists = track.get("Artists")
        artist = track.get("AlbumArtist")
        if isinstance(artists, list) and artists:
            artist = ", ".join(name for name in artists if isinstance(name, str))
        for prop, text in ((RB.RhythmDBPropType.TITLE, track.get("Name") or "未命名曲目"),
                           (RB.RhythmDBPropType.ARTIST, artist),
                           (RB.RhythmDBPropType.ALBUM, track.get("Album"))):
            if isinstance(text, str) and text:
                self.db.entry_set(entry, prop, GObject.Value(GObject.TYPE_STRING, text))
        ticks = track.get("RunTimeTicks")
        if isinstance(ticks, int) and 0 < ticks < 2**63:
            self.db.entry_set(entry, RB.RhythmDBPropType.DURATION,
                              GObject.Value(GObject.TYPE_ULONG, ticks // 10_000_000))
        return entry

    def _clear_tracks(self):
        self._cancel_browse()
        playing = self.player.get_playing_entry()
        if playing is not None and playing.get_entry_type() == self.entry_type:
            self.player.stop()
        self.entry_type.client = None
        self.category.set_active_id("all")
        self.collections.clear()
        self.collection_panel.hide()
        self.db.entry_delete_by_type(self.entry_type)
        self._show_tracks([])

    def _disconnect(self, _widget=None):
        if self.cancelled is not None:
            self.cancelled.set()
            self.cancelled = None
        self.password.set_text("")
        self._clear_tracks()
        self._set_busy(False)
        self.status.set_text("已断开 Jellyfin 连接。")


class JellyfinPlugin(GObject.Object, Peas.Activatable):
    object = GObject.Property(type=GObject.Object)

    def do_activate(self):
        shell = self.object
        db = shell.props.db
        entry_type = db.entry_type_get_by_name(ENTRY_TYPE)
        if entry_type is None:
            entry_type = JellyfinEntryType(
                db=db, name=ENTRY_TYPE, save_to_disk=False,
                category=RB.RhythmDBEntryCategory.NORMAL,
            )
            db.register_entry_type(entry_type)
        self.source = JellyfinSource(shell, entry_type, self)
        shell.register_entry_type_for_source(self.source, entry_type)
        shell.append_display_page(self.source, RB.DisplayPageGroup.get_by_id("shared"))

    def do_deactivate(self):
        self.source._disconnect()
        self.source.delete_thyself()
        self.source = None
