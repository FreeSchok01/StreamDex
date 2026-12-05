# StreamDex Studio

**StreamDex Studio** is the StreamDex-branded broadcast control room built around OBS Studio.

The first milestone is a native Windows desktop controller that communicates with an installed OBS Studio through the official OBS WebSocket v5 interface. This gives StreamDex its own interface while OBS continues to do the actual video capture, compositing, encoding, streaming and recording.

> **Alpha scope:** This project does not yet contain or replace the OBS engine. OBS Studio must be installed and its WebSocket server enabled. The long-term plan is to package a StreamDex-branded OBS build while preserving all required upstream notices and open-source license obligations.

## First milestone

- StreamDex dark broadcast-regie interface
- Connect to OBS WebSocket v5 (default: localhost:4455)
- Read and switch OBS scenes
- Show an OBS scene screenshot in the preview panel
- Start and stop streaming
- Start and stop recording
- List audio inputs and toggle mute
- Remember the WebSocket host and port locally (the password is not stored)

## Requirements

- Windows 10/11
- Python 3.11 or newer
- OBS Studio 28.0 or newer (WebSocket v5 is included by default)
- OBS WebSocket server enabled in **Tools → WebSocket Server Settings**

## Start on Windows

1. Install OBS Studio and enable its WebSocket server.
2. Open the StreamDex Studio folder in a terminal.
3. Run `run_windows.bat`.
4. In StreamDex Studio open **Einstellungen**, enter the WebSocket password and connect.

Manual start:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

## Security

Keep OBS WebSocket authentication enabled. Use a strong password and do not expose port 4455 directly to the public internet. StreamDex Studio does not save the password.

## Roadmap

1. **Regiepult 2.0:** scenes, sources, audio, stream and recording in one workspace.
2. **Intelligent rundown:** timed segments, duration tracking, warnings and one-click scene actions.
3. **Rehearsal mode:** simulate scene and rundown changes without going live.
4. **Mobile/tablet remote:** authenticated local-network control.
5. **StreamDex OBS build:** native branded distribution based on OBS Studio, with the corresponding source-code and license notices.

## Upstream projects and licensing

- OBS Studio: https://github.com/obsproject/obs-studio
- OBS WebSocket: https://github.com/obsproject/obs-websocket

OBS Studio is distributed under **GNU GPL v2 or later**. This initial project talks to an already installed OBS process through its documented WebSocket interface; it does not copy OBS Studio source code into this repository. A future bundled or modified OBS build must retain upstream copyright notices, include the applicable license and meet the corresponding source-code distribution requirements.

StreamDex Studio branding and original interface code are separate from the OBS project. OBS Studio is not affiliated with or endorsed by FreeSchok or StreamDex.
