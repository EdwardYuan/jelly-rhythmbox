# Jellyfin for Rhythmbox

[中文](#中文) · [English](#english)

## 中文

在 Rhythmbox 主窗口中浏览 Jellyfin 的全部曲目、歌单、专辑和艺人，并直接串流播放，无需下载文件或导入本地音乐库。

### 安装或更新

需要支持 Python 3 插件的 Rhythmbox 3.x（GTK 3），以及 PyGObject 和 GStreamer。以下步骤适用于发行版原生安装的 Rhythmbox，不适用于 Flatpak 等沙箱安装。

从仓库根目录运行：

```sh
./install.sh
```

脚本将插件安装或更新到 `${XDG_DATA_HOME:-$HOME/.local/share}/rhythmbox/plugins/jellyfin`，无需 `sudo`，不会修改现有连接设置。完全退出并重新打开 Rhythmbox，然后在「插件」中启用 **Jellyfin**。

### 连接和播放

1. 在侧栏打开 **Jellyfin**。填写服务器的最终地址（例如 `https://music.example.com` 或带子路径的 `https://music.example.com/jellyfin`），输入有权访问音乐库的 Jellyfin 用户名和密码，然后点击「连接并加载音乐」。
2. 选择「全部曲目」「歌单」「专辑」或「艺人」。单击左侧的歌单、专辑或艺人查看对应曲目；双击左侧条目，或点击「从头播放」，从第一首开始。双击右侧任意曲目可从该曲目开始播放。
3. 使用 Rhythmbox 的播放、暂停和切歌控件。歌单保留 Jellyfin 的曲目顺序和重复歌曲，跳过非音频条目。浏览其他列表不会改变当前播放顺序。点击「断开连接」会停止当前 Jellyfin 播放并清空列表。

### 连接设置与播放限制

- 成功连接后，只保存服务器地址、用户名和客户端设备 ID，不保存密码或会话令牌。重启后需要重新输入密码。
- 建议使用 HTTPS。插件不会跟随登录和曲目列表请求中的重定向，请填写浏览器跳转后的最终服务器地址。
- 插件直接串流源文件，不转码。可播放的格式取决于本机安装的 GStreamer 解码器。

### 测试

在仓库根目录运行客户端测试。测试使用本地模拟服务，无需真实 Jellyfin 实例：

```sh
python3 -m unittest discover -s tests -v
```

## English

Browse Jellyfin tracks, playlists, albums, and artists in the main Rhythmbox window. Stream music without downloading it first or importing it into your local library.

### Install or update

Requires Rhythmbox 3.x (GTK 3) with Python 3 plugin support, PyGObject, and GStreamer. These instructions are for a native distro installation of Rhythmbox, not a sandboxed installation such as Flatpak.

Run from the repository root:

```sh
./install.sh
```

The script installs or updates the plugin in `${XDG_DATA_HOME:-$HOME/.local/share}/rhythmbox/plugins/jellyfin`. It does not require `sudo` or change existing connection settings. Fully quit and reopen Rhythmbox, then enable **Jellyfin** in the Plugins dialog.

### Connect and play

The plugin's controls are currently labeled in Chinese. The labels below match what you will see.

1. Open **Jellyfin** in the sidebar. Enter the final server URL (for example, `https://music.example.com` or `https://music.example.com/jellyfin` if hosted under a subpath). Enter the username and password of an account with access to the music library, then click **连接并加载音乐** (Connect and load music).
2. Choose **全部曲目** (All tracks), **歌单** (Playlists), **专辑** (Albums), or **艺人** (Artists). Select a playlist, album, or artist on the left to see its tracks. Double-click it or click **从头播放** (Play from beginning) to start with the first track. Double-click any track on the right to start there instead.
3. Use Rhythmbox's playback controls to play, pause, or skip. Playlists retain Jellyfin's track order and repeated songs, and skip non-audio items. Browsing another list does not change the current playback order. Click **断开连接** (Disconnect) to stop Jellyfin playback and clear the lists.

### Connection settings and playback limits

- After a successful connection, the plugin remembers the server address, username, and client device ID. It does not save your password or session token. Enter your password again after restarting Rhythmbox.
- Use HTTPS when possible. The plugin does not follow redirects for sign-in or library requests, so enter the final server URL.
- The plugin streams the original files without transcoding. Supported formats depend on the GStreamer decoders installed on your system.

### Tests

Run the client tests from the repository root. They use a local mock server and do not require a Jellyfin instance:

```sh
python3 -m unittest discover -s tests -v
```
