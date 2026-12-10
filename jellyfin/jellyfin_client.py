"""Jellyfin API access; no Rhythmbox or GTK dependencies."""

import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class JellyfinError(Exception):
    pass


def server_url(value):
    value = value.strip().rstrip("/")
    try:
        parts = urlsplit(value)
        valid = (
            parts.scheme in ("http", "https")
            and parts.hostname
            and parts.username is None
            and parts.port != 0
            and not any(c.isspace() or ord(c) < 32 for c in value)
            and not any(c in value for c in "?#\\")
        )
    except ValueError:
        valid = False
    if not valid:
        raise JellyfinError("请输入有效的 HTTP 或 HTTPS 服务器地址。")
    return value


class NoRedirect(HTTPRedirectHandler):
    # Do not forward passwords or auth headers to redirect targets.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class JellyfinClient:
    def __init__(self, address, device_id):
        self.address = server_url(address)
        self.authorization = (
            'MediaBrowser Client="Rhythmbox", Device="Rhythmbox", '
            f'DeviceId="{device_id}", Version="1.0"'
        )
        self.opener = build_opener(NoRedirect())
        self.token = None
        self.user_id = None

    def _request(self, path, params=None, data=None):
        url = self.address + path
        if params:
            url += "?" + urlencode(params)
        auth = self.authorization
        if self.token:
            auth += f', Token="{self.token}"'
        headers = {"Accept": "application/json", "Authorization": auth}
        body = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data).encode("utf-8")
        try:
            with self.opener.open(Request(url, body, headers), timeout=15) as response:
                return json.load(response)
        except HTTPError as exc:
            exc.close()
            if exc.code in (401, 403):
                raise JellyfinError("Jellyfin 拒绝访问，请检查账号、密码和权限。") from None
            if 300 <= exc.code < 400:
                raise JellyfinError("服务器返回重定向，请填写最终的 Jellyfin 地址。") from None
            raise JellyfinError(f"Jellyfin 请求失败（HTTP {exc.code}）。") from None
        except (HTTPException, OSError, ValueError):
            raise JellyfinError("无法读取 Jellyfin 响应，请检查服务器地址、网络和 TLS 证书。") from None

    def login(self, username, password):
        result = self._request(
            "/Users/AuthenticateByName", data={"Username": username, "Pw": password}
        )
        try:
            token, user_id = result["AccessToken"], result["User"]["Id"]
            if not all(isinstance(value, str) and value for value in (token, user_id)):
                raise ValueError
            if not token.isascii() or not token.isprintable() or any(c in ' "\\' for c in token):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise JellyfinError("服务器未返回有效的 Jellyfin 登录信息。") from None
        self.token, self.user_id = token, user_id

    def collections(self, kind, cancelled):
        if kind == "artists":
            return self._pages("/Artists", cancelled, IncludeItemTypes="Audio",
                               SortBy="SortName")
        item_type = {"playlists": "Playlist", "albums": "MusicAlbum"}[kind]
        return self._items(item_type, cancelled, SortBy="SortName")

    def tracks(self, cancelled, kind="all", item_id=None):
        if kind == "playlists":
            path = "/Playlists/" + quote(item_id, safe="") + "/Items"
            return (item for item in self._pages(path, cancelled, allow_repeats=True)
                    if item.get("Type") == "Audio")
        if kind == "albums":
            return self._items("Audio", cancelled, ParentId=item_id,
                               SortBy="ParentIndexNumber,IndexNumber,SortName")
        if kind == "artists":
            return self._items("Audio", cancelled, ArtistIds=item_id,
                               SortBy="Album,ParentIndexNumber,IndexNumber,SortName")
        return self._items("Audio", cancelled, SortBy="SortName")

    def _items(self, item_type, cancelled, **params):
        return self._pages("/Items", cancelled, IncludeItemTypes=item_type,
                           Recursive="true", **params)

    def _pages(self, path, cancelled, allow_repeats=False, **params):
        start = 0
        seen = set()
        while not cancelled():
            result = self._request(path, params={
                **params,
                "UserId": self.user_id,
                "StartIndex": start,
                "Limit": 200,
                "EnableImages": "false",
            })
            items = result.get("Items") if isinstance(result, dict) else None
            if not isinstance(items, list):
                raise JellyfinError("服务器未返回有效的 Jellyfin 列表。")
            if not items:
                return
            page = []
            for item in items:
                item_id = item.get("Id") if isinstance(item, dict) else None
                if isinstance(item_id, str) and item_id and (allow_repeats or item_id not in seen):
                    if not allow_repeats:
                        seen.add(item_id)
                    page.append(item)
            if not page:
                raise JellyfinError("Jellyfin 返回了重复或无效的分页。")
            yield from page
            start += len(items)
            total = result.get("TotalRecordCount")
            if isinstance(total, int) and start >= total:
                return

    def stream_url(self, item_id):
        path = "/Audio/" + quote(item_id, safe="") + "/stream"
        return self.address + path + "?" + urlencode({
            "static": "true",
            "api_key": self.token,
        })
