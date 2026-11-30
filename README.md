# free-image-openai（免费生图版）

一个 **OpenAI 兼容的图片生成服务**，底层使用 Pollinations 和 a0.dev 两个免费生图上游。
提供 OpenAI 风格的 `POST /v1/images/generations` 接口，可直接替换 OpenAI 生图的
`base_url`。

> OpenAI-compatible gateway，非 OpenAI 官方服务。

## 项目简介

- 提供 OpenAI 风格的 `POST /v1/images/generations` 接口，可直接替换 OpenAI 生图的
  `base_url`。
- 上游使用 Pollinations 和 a0.dev，无需付费 Key。
- 支持 `png`、`jpeg`、`webp` 三种输出格式。
- `auto` 模式：Pollinations 优先，失败自动降级 a0.dev；并记住 Pollinations
  上次调用时间，未满 `POLLINATIONS_MIN_INTERVAL` 秒时直接跳过它。
- 内置限流、有界队列、熔断、重试等稳定性能力。
- 镜像精简：仅依赖 Flask、gevent、requests、Pillow。

## 目录结构

```text
free-image/
├── app/
│   ├── config.py
│   ├── handle_text.py
│   ├── image_handler.py
│   ├── ratelimit.py
│   ├── server.py
│   └── utils.py
├── .dockerignore
├── .env
├── .gitignore
├── changelog/
│   └── 0.0.1.md
├── images/
├── deploy.sh
├── docker-compose.yml
├── Dockerfile
└── README.md
```

## 环境要求

- Docker 24+（推荐）
- 或 Python 3.12+（本地开发）
- 服务器需要能访问 Pollinations 和 a0.dev

## 快速部署

### 方式一：Docker Compose 一键构建并启动（推荐）

```bash
# 1. 修改配置文件
# 编辑 .env，至少修改 API_KEY 和 PORT

# 2. 本地构建并启动
docker compose up -d --build

# 3. 检查健康状态
curl http://127.0.0.1:5050/health
```

### 方式二：本地源码构建镜像

```bash
docker build -t free-image-openai:0.0.1 .
docker tag free-image-openai:0.0.1 yvtou/free-image-openai:0.0.1

# 修改 .env 后启动
docker compose up -d
```

### 方式三：不使用 Docker，直接运行

```bash
cd free-image

python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install \
  flask==3.1.3 \
  gevent==26.9.0 \
  python-dotenv==1.2.4 \
  requests==2.32.4 \
  pillow==11.3.0

cd app
python server.py
```

非 Docker 运行时，服务默认监听 `0.0.0.0:5050`。

## 配置说明

所有配置都从同目录的 `.env` 文件读取，请直接修改该文件。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `API_KEY` | 无（必须修改） | 接口鉴权密钥，调用时使用 `Authorization: Bearer <API_KEY>` |
| `PORT` | `5050` | 对外暴露的宿主机端口，容器内部固定为 `5050` |
| `IMAGE_MODELS` | `auto,pollinations,a0dev` | `/v1/models` 暴露的模型 ID，逗号分隔 |
| `DEFAULT_PROVIDER` | `auto` | 默认上游：`auto` / `pollinations` / `a0dev` |
| `DEFAULT_SIZE` | `1024x1024` | 默认图片尺寸 |
| `DEFAULT_RESPONSE_FORMAT` | `b64_json` | 默认返回方式：`url` / `b64_json` |
| `DEFAULT_OUTPUT_FORMAT` | `png` | 默认输出格式：`png` / `jpeg` / `webp` |
| `REQUIRE_API_KEY` | `True` | 是否强制鉴权 |
| `RESIZE_TO_REQUESTED` | `True` | 是否生成后缩放到请求尺寸 |
| `PROMPT_CLEANING` | `True` | 是否清洗提示词 |
| `IMAGE_RETRY_ATTEMPTS` | `2` | 固定单一上游时的重试次数 |
| `IMAGE_RATE_LIMIT` | `1` | 每秒允许的生成请求数，`0` 表示不限速 |
| `POLLINATIONS_MIN_INTERVAL` | `45` | Pollinations 两次调用的最小间隔秒数 |

## 使用方法

### 基础生图

```bash
curl -X POST http://127.0.0.1:5050/v1/images/generations \
  -H "Authorization: Bearer sk-你的密钥" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "auto",
    "prompt": "a cute orange cat",
    "size": "1024x1024",
    "response_format": "b64_json",
    "output_format": "png"
  }'
```

返回：

```json
{
  "created": 1764480000,
  "data": [
    { "b64_json": "iVBORw0KGgo..." }
  ]
}
```

### OpenAI Python SDK

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:5050/v1",
    api_key="sk-你的密钥",
)

response = client.images.generate(
    model="a0dev",
    prompt="a blue fox",
    size="1024x1024",
    response_format="b64_json",
)

print(response.data[0].b64_json)
```

### 返回 URL

```bash
curl -X POST http://127.0.0.1:5050/v1/images/generations \
  -H "Authorization: Bearer sk-你的密钥" \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","prompt":"a green forest","response_format":"url"}'
```

## API 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/health`、`/healthz` | 健康检查 |
| `POST` | `/v1/images/generations`、`/images/generations` | OpenAI 生图 |
| `GET/POST` | `/v1/models`、`/models`、`/v1/images/models`、`/images/models` | 模型列表 |
| `GET` | `/v1/models/<id>`、`/models/<id>` | 单个模型信息 |

除 `/health` 和 `/healthz` 外，其余接口在 `REQUIRE_API_KEY=True` 时都需要鉴权。

## 兼容信息

### OpenAI 兼容

支持 `POST /v1/images/generations`、`GET /v1/models` 等 OpenAI 风格接口。
可直接把 OpenAI SDK 的 `base_url` 指向 `http://<服务地址>:<端口>/v1`。

支持参数：

- `prompt`：图片描述。
- `model`：`auto`、`pollinations`、`a0dev`。
- `n`：生成张数，1-10，顺序生成。
- `size`：宽x高，例如 `1024x1024`、`1792x1024`。
- `response_format`：`url` 或 `b64_json`。
- `output_format`：`png` / `jpeg` / `webp`，仅对 `b64_json` 生效。
- `seed`：扩展参数，固定随机种子。
- `quality` / `style` / `background` / `moderation` / `output_compression` / `user`：
  接受但忽略。

> 本服务只提供“文生图”。如果目标工具调用 `/v1/images/edits` 或
> `/v1/images/variations`（图生图），本服务不提供这两个能力。

## 行为说明

- 同步阻塞：一次请求等图片生成完才返回，没有 id + 轮询。
- `response_format=url`：返回上游原始 URL，不下载、不转换。Pollinations 永远
  JPEG；a0.dev 通过 `format` 选格式。
- `response_format=b64_json`：网关下载并返回纯 base64（不带
  `data:image/...;base64,` 前缀），支持 `output_format` 转换。
- `size` 只控比例，实际像素受上游限制；开启 `RESIZE_TO_REQUESTED` 后统一到请求尺寸。

## 已验证项

- `GET /health`：`status=ok`
- `GET /v1/models`：标准 OpenAI 模型列表格式
- `POST /v1/images/generations`：`b64_json` 输出 PNG/JPEG/WebP
- `POST /v1/images/generations`：`url` 输出上游 URL
- `auto` 降级：Pollinations 限流时自动切到 a0.dev
- `n>1`：多图顺序生成
- API Key 鉴权：缺失或错误密钥返回 `401`

## 常见问题

### 为什么 `auto` 模式有时比固定上游慢？

`auto` 会先尝试 Pollinations，等它返回 402/429/503 或超时后才降级 a0.dev；
固定 `model=a0dev` 会跳过这次尝试，通常更快。

### 为什么图片比请求的 `size` 小？

上游本身有分辨率上限：Pollinations 最大约 `768x768` 面积，a0.dev 按 `aspect`
输出固定档位。开启 `RESIZE_TO_REQUESTED=True`（默认）会用 Pillow 缩放到请求尺寸。
