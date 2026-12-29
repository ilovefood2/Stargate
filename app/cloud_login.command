#!/bin/zsh -f
# Only these signed launchers are opened by the app, one per provider.
set -eu
resources="${0:A:h}"
cd "$resources/../../.."
tools=$(/usr/bin/python3 -ISB -c 'import sys;sys.path.insert(0,sys.argv[1]);import cloud;print(cloud.BIN)' "$resources")
case "${0:t:r}" in
    deepinfra) exec "$tools/python" -IB "$resources/deepinfra_client.py" configure ;;
    deepinfra-forget) exec "$tools/python" -IB "$resources/deepinfra_client.py" forget ;;
    colab-switch)
        echo "Colab CLI · 切换账号会清除本机已保存的登录和运行时连接。已有实例不会自动停止。"
        echo "请先确认没有其他活动会话。输入 SWITCH 继续，直接回车取消。"
        read -r choice
        [[ "$choice" == SWITCH ]] || exit 0
        "$tools/colab" logout
        exec "$tools/colab" usage ;;
    colab)  exec "$tools/colab" usage ;;
    runpod) exec "$tools/rp" login ;;
    modal)  exec "$tools/modal" setup ;;
    *) exit 2 ;;
esac
