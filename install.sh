#!/bin/sh
set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
source_dir="$repo_dir/jellyfin"
plugin_dir="${XDG_DATA_HOME:-$HOME/.local/share}/rhythmbox/plugins/jellyfin"

set -- jellyfin_source.plugin jellyfin_source.py jellyfin_client.py
for file do
    if [ ! -r "$source_dir/$file" ]; then
        printf '缺少插件文件：%s\n' "$source_dir/$file" >&2
        exit 1
    fi
done

mkdir -p -- "$plugin_dir"
for file do
    install -m 644 -- "$source_dir/$file" "$plugin_dir/$file"
done

printf 'Jellyfin 插件已安装到：%s\n' "$plugin_dir"
printf '请完全退出并重新打开 Rhythmbox，然后在「插件」中启用 Jellyfin。\n'
