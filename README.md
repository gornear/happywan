# comfyui-happywan

[English](README_EN.md) | 中文说明

用于 **阿里云百炼（Model Studio）** 的 ComfyUI 节点：**HappyWan** 全能参考
视频生成。通过 HTTP 直接调用百炼 API，把生成的视频接回 ComfyUI 的 `VIDEO`
流，可保存、预览或继续接其他节点。

HappyWan 支持文生视频、图生视频（首帧 / 尾帧 / 首尾帧）、参考生视频、视频
编辑和视频延长，最长 45 秒，默认 24 fps，最多 70 个参考输入（50 张图片、
10 个视频、10 个音频）。

> **为什么有 HappyWan Task List**：百炼的视频生成是异步任务，提交后要轮询
> 结果。**HappyWan Task List** 节点在 ComfyUI 队列之外直接通过 HTTP 浏览、
> 自动刷新并取消排队中的任务，生成期间也能用。

## 预览
![preview](img/example.jpg)

## 功能

| 节点 | 说明 |
|---|---|
| **HappyWan Text to Video** | 文生视频 |
| **HappyWan Image to Video** | 图生视频，首帧、尾帧或首尾帧 |
| **HappyWan Reference to Video** | 参考生视频，参考图片 / 视频 / 音频 |
| **HappyWan Video Edit** | 视频编辑，按提示词修改参考视频 |
| **HappyWan Video Extend** | 视频延长，按提示词延长参考视频 |
| **HappyWan Query Task** | 按任务 ID 查询并等待出片 |
| **HappyWan Task List** | 浏览、自动刷新、取消排队中的任务，不经过 ComfyUI 执行队列 |
| **Bailian LLM** | 调用百炼的 OpenAI 兼容对话接口，返回文本，可用来把用户输入转成视频提示词或描述图片。支持最多 5 张图片（视觉模型），模型下拉只列文本和视觉模型（可手填任意模型 ID） |

其他特性：

- 每个生成节点都有 **model** 下拉：`happywan`（标准版，默认，便宜）或
  `happywan-prime`（优速版，出片更快，输出单价贵 50%）
- 阻塞（等待出片）与非阻塞（立即返回任务 ID）两种模式
- 参考素材：图片 / 音频可用 ComfyUI 本地节点，也可用公网 URL 或 `oss://` 引用；
  **参考视频只能用文本节点传入的公网 URL 或 `oss://` 引用**（不支持 Load Video）

## 素材规则

- **图片**：ComfyUI 的 `IMAGE` 会转成 base64 内联。超过 API 限制（单边
  `[240, 8000]`、长宽比 ≤ 8:1、≤ 30 MB）时自动缩小到合规尺寸，不会拒绝工作流。
- **音频**：ComfyUI 的 `AUDIO` 会编码成 16-bit PCM WAV 内联。超过 45 秒或
  15 MB 会报错并说明限制。
- **视频**：**不支持 ComfyUI 默认的 Load Video 节点**。参考视频只接受
  **文本节点（如 String / Primitive）传入的公网 URL 或 `oss://` 引用字符串**，
  因为百炼 API 不接受内联视频。把本地视频接到参考视频槽位会被拒绝并提示
  这两种可行方式。
- **字符串**：一律原样透传，即公网 URL 或 `oss://` 引用。

## 安装

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/gornear/happywan.git
pip install -r comfyui-happywan/requirements.txt
```

重启 ComfyUI。节点出现在 `api node/HappyWan` 分类下。

唯一依赖是 `httpx`，ComfyUI 已自带。

## 配置凭证

在 `comfyui-happywan/` 下新建 `api_keys.json`（可复制 `api_keys.json.example`）：

```json
[
  {
    "customName": "Bailian-Main",
    "apiKey": "你的百炼 API Key",
    "workspaceId": "你的业务空间 ID",
    "region": "cn-beijing"
  }
]
```

- `customName` 是节点里唯一暴露的值，密钥本身不会写进工作流。
- `workspaceId` 填入 Endpoint 的 `{WorkspaceId}` 段。
- `region` 选择地域，默认 `cn-beijing`。可选：`cn-beijing`、
  `ap-southeast-1`、`ap-northeast-1`、`eu-central-1`、`us-east-1`、
  `cn-hongkong`。

> 模型、Endpoint URL 和 API Key 必须属于同一地域，跨地域调用会失败。

## 更新

```bash
cd ComfyUI/custom_nodes/comfyui-happywan
git pull
```

然后重启 ComfyUI。`requirements.txt` 有变动时再跑一次
`pip install -r requirements.txt`。

## 测试环境

本项目在 **Debian 13** 上开发并测试。
