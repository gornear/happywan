# comfyui-happywan

English | [中文说明](README.md)

ComfyUI nodes for **Alibaba Cloud Model Studio (百炼)** **HappyWan** all-in-one
reference video generation. The pack calls the Model Studio HTTP API directly
and turns the generated video into a normal ComfyUI `VIDEO` value, so it can be
saved, previewed, or fed into other nodes.

HappyWan supports text-to-video, image-to-video (first frame / last frame /
both), reference-to-video, video edit, and video extend. It generates up to 45
seconds at 24 fps by default, with up to 70 reference inputs (50 images, 10
videos, 10 audios).

> **Why HappyWan Task List**: Model Studio video generation is asynchronous, so
> a submission has to be polled for its result. The **HappyWan Task List** node
> browses, auto-refreshes, and cancels queued tasks over HTTP, outside the
> ComfyUI queue, so it keeps working while a generation is running.

## Preview
![preview](img/example.jpg)

## Features

| Node | Description |
|---|---|
| **HappyWan Text to Video** | Generate from a text prompt |
| **HappyWan Image to Video** | First frame, last frame, or both |
| **HappyWan Reference to Video** | Reference images / videos / audio |
| **HappyWan Video Edit** | Edit a reference video with a text instruction |
| **HappyWan Video Extend** | Extend a reference video with a text instruction |
| **HappyWan Query Task** | Fetch one task by id and wait for its video |
| **HappyWan Task List** | Browse, auto-refresh, and cancel queued tasks, outside the ComfyUI queue |
| **Bailian LLM** | Calls Model Studio's OpenAI-compatible chat endpoint and returns text, for turning a user prompt into a video prompt or describing an image. Supports up to 5 images for vision models; its model dropdown lists only text and vision models (any id can still be typed) |

Other features:

- Every generation node has a **model** combo: `happywan` (standard, default,
  cheaper) or `happywan-prime` (faster, output costs 50% more)
- Blocking (wait for the video) and non-blocking (return the task id) modes
- Reference media: images / audio can come from local ComfyUI nodes, a public URL,
  or an `oss://` reference; **a reference video can only be a public URL or an
  `oss://` reference string passed from a text node** (Load Video is not supported)

## Media rules

- **Image**: a ComfyUI `IMAGE` is inlined as base64. When it breaks the API
  limits (single edge `[240, 8000]`, aspect ratio ≤ 8:1, ≤ 30 MB) it is
  downscaled to fit instead of rejecting the workflow.
- **Audio**: a ComfyUI `AUDIO` is encoded to 16-bit PCM WAV and inlined. A clip
  longer than 45 s or larger than 15 MB is refused with the limit named.
- **Video**: the default ComfyUI **Load Video node is not supported**. A
  reference video is only accepted as a **public URL or an `oss://` reference
  string passed from a text node** (such as String / Primitive), because the API
  does not accept an inlined video. Connecting a local video to a reference
  video slot is refused with both ways forward.
- **String**: passed through unchanged, as a public URL or an `oss://` reference.

## Install

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/gornear/happywan.git
pip install -r comfyui-happywan/requirements.txt
```

Restart ComfyUI. The nodes appear under the `api node/HappyWan` category.

The only dependency is `httpx`, which ComfyUI already ships.

## Configure credentials

Create `api_keys.json` under `comfyui-happywan/` (copy `api_keys.json.example`):

```json
[
  {
    "customName": "Bailian-Main",
    "apiKey": "your-dashscope-api-key-here",
    "workspaceId": "your-workspace-id",
    "region": "cn-beijing"
  }
]
```

- `customName` is the only value a node exposes; the secret is never written
  into the workflow.
- `workspaceId` fills the `{WorkspaceId}` segment of the endpoint.
- `region` selects the region and defaults to `cn-beijing`. Options:
  `cn-beijing`, `ap-southeast-1`, `ap-northeast-1`, `eu-central-1`,
  `us-east-1`, `cn-hongkong`.

> The model, the endpoint URL, and the API key must all belong to the same
> region. A cross-region call fails.

## Update

```bash
cd ComfyUI/custom_nodes/comfyui-happywan
git pull
```

Then restart ComfyUI. Re-run `pip install -r requirements.txt` when
`requirements.txt` changes.

## Tested on

This project is developed and tested on **Debian 13**.
