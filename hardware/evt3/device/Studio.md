# 玻璃工坊 · Studio EVT3

打开 [工坊](studio/Glass-Studio.html) 即可离线画图、改编或分享。Mac 用户也可双击同目录的 [打开玻璃工坊.command](打开玻璃工坊.command) 启动电脑端联动，按 Ctrl+C 停止。使用 Python 3.10 或更新版本。以下命令从项目根目录执行。

## 从画稿到两块显示板

1. 首次默认是光标。运行中展开为代码括号，完成时变成对勾。可切换星芽、信使或空白模板。用画笔逐格画三张 18 × 18 图，也可以从 PNG、JPEG 或 WebP 生成当前动作。透明与深黑像素不发光，建议主体明亮、占画布七成以上。用撤销恢复当前修改。
2. 在玻璃上依次轻点一到六次。完成时按记录的节奏闪动。导出 GIF，另存 JSON 备份。改编时可更换署名，保留最近八条来源。可分享文件给其他人，平台转码可能剥离 GIF 中的可编辑数据。导入动画只识别工坊的原始 GIF。没有联网发布、云账号或公共作品库。
3. 给已刷 `1.2-evt3-studio` 的 Nova 或 Prism 接一根 USB 数据线。桌面 Chrome 打开工坊，选择“写入显示板”，在串口选择器指定该显示板。核对识别的型号后确认。两块板须分别写入，可以使用不同作品。写入时关闭其他占用该端口的工具。Node-1 只负责发送状态。
4. 只有 989 字节的像素与节奏数据进入显示板，程序和配对区保持不变。写入按 48 字节分段，CRC32、三张调色板索引图和节奏检查通过后一次提交 NVS，再回读比对。没有断电实测前请保留源稿。切换 Luma 或恢复光标也会覆盖当前板端作品。
5. 串口 `test on` 优先显示校准图，`test off` 回到角色。Nova 另有实验命令 `knock on`、`knock off`。默认关闭。加速度变化超过 480 mg 且满足静止与去抖条件时，仅在待机响应。阈值待装壳实测。Prism 没有敲击传感器，可用按键或主机信号。

也可以运行以下命令。串口功能使用 pyserial，开发环境可直接选 ESP-IDF Python。作品可用工坊 JSON 或包含 GLASSART001 扩展的 GIF。单独提供作品路径可仅做格式检查。

```bash
python3 device/artwork.py device/studio/Cursor.json
python3 device/artwork.py --nova NOVA_PORT --prism PRISM_PORT device/studio/Starbud.json
python3 device/artwork.py --nova NOVA_PORT info
python3 device/artwork.py --prism PRISM_PORT reset
```

## Codex 联动

```bash
python3 device/companion.py run --open
# 有板时改用以下命令之一。替换端口占位符
python3 device/companion.py run --node NODE_PORT --open
python3 device/companion.py run --nova NOVA_PORT --prism PRISM_PORT --open
```

服务绑定 127.0.0.1。无板时点“跟随 Codex”查看状态。有板时串口自动跟随，工坊上的暂停只影响浏览器预览。优先连接 Node-1 的 J3，由它把状态发给配对的两个显示板，两台需要处于 `face auto`。也可只接一个显示端。先核对实物上的板型与端口。串口断开后查明原因并重启桥接。

### 方式一，项目 Hooks

本机当前目录已生成项目专用的 `.codex/hooks.json`。使用 [Codex Hooks](https://developers.openai.com/codex/hooks/) 的客户端需先在可信项目中逐项审核，CLI 可通过 `/hooks` 查看和启用。更换电脑或目录须重新生成。没有自动授信，也不改全局设置。其他项目先输出候选配置，将所需条目合并至其 `.codex/hooks.json`，保留已有命令。

```bash
python3 device/companion.py hooks
```

提交任务及调用工具时为处理中，等待授权时为等待输入，Stop 时显示本轮结束。Stop 仅说明回合结束，无法证明任务完成或硬件安全。Hook 丢弃输入内容，只写状态名到当前用户的 `~/.rwc-glass/face`。多个会话默认显示最近事件，可通过全局参数 `--folder 路径` 区分不同项目，生成 Hooks 和运行桥接须使用同一路径。

### 方式二，CLI 事件流

在第二个终端运行自己的 [Codex CLI 任务](https://developers.openai.com/codex/noninteractive/)，例如下列命令。正常 Codex 调用按账号规则计量。事件流仅解析类型，选项 `--show-reply` 将答复留在终端。不要同时对同一个任务开启两条路径。

```bash
codex exec --json --sandbox read-only "概述当前工程" | python3 device/companion.py events --show-reply
```

开始和工具执行显示处理中，答复显示回复中，结束显示完成，失败显示异常。完成保持 6 秒，故障保持 8 秒，处理状态没有新事件 120 秒后交还自动模式。电脑程序正常退出时下发 `face auto`，异常退出后板端手动状态也会超时。只允许选择状态，没有工业控制命令。可离线发送测试事件。

```bash
printf '%s\n' '{"type":"turn.started"}' | python3 device/companion.py events
printf '%s\n' '{"type":"turn.completed"}' | python3 device/companion.py events
```

## 可选对话

与 Codex 联动互相独立。仅在自行配置环境变量 `OPENAI_API_KEY` 且明确接受 API 用量费用后，用 `python3 device/companion.py run --chat --open` 启用。可另加 `--node NODE_PORT`。默认使用 gpt-4.1-mini，可通过 `RWC_CHAT_MODEL` 变更。密钥只由本机 Python 进程读取。对话页面在本机运行，不开放局域网访问。请只在可信电脑使用。

点击“与角色对话”，输入文字，或使用电脑麦克风转写并核对。浏览器语音输入可能将音频交给浏览器厂商，朗读依赖系统或浏览器语音服务。只有点击发送才向 OpenAI Responses 提交本轮及最近三轮文字，关闭工具调用，设置 store=false。点击清空移除页面历史。没有接管 Nova 的麦克风与扬声器，Prism 无板载音频。尚未用付费模型、真实语音或实板验收。
