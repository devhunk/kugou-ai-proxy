# kugou2api

将酷狗音乐的酷小狗接口封装为 **OpenAI 兼容 API**，支持流式/非流式输出、多轮上下文和扫码登录。

**模型指纹如下**

![模型指纹](./fingerprint.png)

## ✨ 项目特性

- **OpenAI 兼容**：支持 `/v1/chat/completions` 与 `/v1/models`，可直接接入 Cherry Studio、NextChat、One API 等客户端
- **流式与非流式双模式**：实时透传上游 SSE 文本增量；非流式自动聚合完整回复
- **多轮上下文与角色支持**：解析 OpenAI `messages`
- **扫码登录与终端二维码**：二维码直接打印在终端，同时保存 `login_qr.png`，登录态持久化到本地自动复用
- **可选 Bearer 鉴权**：通过 `--api-key` 或 `KUGOU_API_KEY` 开启密钥校验，默认不校验。
- **轻量部署**：仅依赖 `Flask`、`requests` 和 `Pillow`

## 🚀 服务端启动

```powershell
python server.py
```

默认监听 `8000`端口

| 环境变量 / 参数               | 说明                               | 默认值    |
| ----------------------------- | ---------------------------------- | --------- |
| `--host` / `HOST`             | 监听地址                           | `0.0.0.0` |
| `--port` / `PORT`             | 监听端口                           | `8000`    |
| `--api-key` / `KUGOU_API_KEY` | 接口 Bearer 鉴权密钥（留空不校验） | 空        |

如果 `kugou_session.json` 不存在或失效，启动时会在**终端打印二维码**（同时保存图片 `login_qr.png`），用手机酷狗 App 扫码即可；也可以单独执行：

```powershell
python main.py --login
```

## 接口

- `GET /health`：健康检查（无需鉴权）
- `GET /v1/models`：模型列表，模型名为 `kugou-ai`
- `POST /v1/chat/completions`：OpenAI 兼容对话接口

### 接入示例

任何兼容 OpenAI API 的客户端：

```text
Base URL: http://127.0.0.1:8000/v1
API Key:  与启动时 --api-key 一致（未设置则任意填写）
Model:    kugou-ai
```

直接调用：

```powershell
curl http://127.0.0.1:8000/v1/chat/completions `
  -H "Content-Type: application/json" `
  -d '{"model":"kugou-ai","messages":[{"role":"user","content":"天空为什么是蓝色的？"}],"stream":false}'
```

### 说明

- **由于酷狗的限制，对话是绑定在userid上，暂时没办法新开对话获得全新的上下文**
- 传入非空 `session_id`（请求体字段或请求头 `X-Session-ID`）可复用上游 `session_id`。

## 模型指纹测试

- 通过模型指纹测试检测，当前酷小狗背后实际使用的模型排名第一候选为 **`mimo-v2.5-pro`**（小米 **MiMo** 系列）。

## 测试

```powershell
python -m unittest discover -s tests -v
```

## ⚠️ 免责声明

1. 本项目为个人学习与研究用途的非官方技术封装，与酷狗音乐及其关联方无任何隶属、授权或合作关系，“酷狗”等相关商标及权利归其各自权利人所有。
2. 本项目通过非公开接口实现功能，相关接口可能随时变更、限制或关停；使用本项目可能导致请求失败、账号被限制或封禁等后果，使用者需自行承担全部风险。
3. 使用本项目时请遵守国家法律法规、平台用户协议及版权规定，不得用于商业售卖、批量滥用、绕过付费或会员机制、侵犯他人知识产权及其他违法违规用途。
4. 请妥善保管扫码登录态、`kugou_session.json` 及 API 密钥，因泄露、共享或部署在公网无鉴权环境造成的损失由使用者自行承担。
5. 使用本项目即视为你已阅读并同意以上条款；因使用或无法使用本项目而产生的任何直接或间接损失，项目作者不承担任何责任。

[Linux.do](https://linux.do)

## 项目致谢

[fanzha-ai-proxy](https://github.com/lfzk550/fanzha-ai-proxy) — 感谢本项目提供的思路与参考
