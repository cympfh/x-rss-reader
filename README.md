# x-rss-reader

X (Twitter) 風の共有 RSS リーダーです。ログインはなく、登録フィード・タイムライン・ブックマーク・設定はすべてサーバー側の SQLite に保存されます。`https://s.cympfh.cc/x` へのサブパス配信を想定しています。

## 特徴

- X のタイムラインに寄せた 3 カラム UI（デスクトップ / タブレット 2 カラム / モバイル 1 カラム + 下部ナビ）
- ダークテーマが既定。設定画面からライトテーマへ切り替え可能
- RSS 2.0 / Atom の取得、重複排除、OGP プレビュー、相対時間（JST）
- 認証なし。状態はブラウザではなくサーバーの SQLite（WAL）に保存
- 初回起動時に `https://s.cympfh.cc/rss` を自動登録し、バックグラウンドで取得
- `ROOT_PATH` と相対 URL により `/` でも `/x/` でも同じフロントエンドが動作

## 必要環境

- Python 3.12
- Docker / Docker Compose（任意）

## ローカル起動

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
mkdir -p data
DB_PATH=./data/x-rss-reader.db PORT=8092 uvicorn app.main:app --host 0.0.0.0 --port 8092
```

ブラウザで http://127.0.0.1:8092/ を開きます。

## Docker

```bash
docker compose up --build
```

- データは `./data:/app/data` に永続化されます
- 既定では `127.0.0.1:8092` にバインドします
- nginx から Docker ブリッジ経由で繋ぐ場合は `docker-compose.yml` のコメントを参照してください

nginx で `https://s.cympfh.cc/x/` に載せる例:

```nginx
location /x/ {
    proxy_pass http://127.0.0.1:8092/;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

プレフィックスを剥がさずアプリへ渡す場合は `ROOT_PATH=/x` を設定し、`/x/` でも配信できます。フロントエンドは `./api/...` と `./static/...` の相対 URL を使います。

## 環境変数

| 変数 | 既定値 | 説明 |
| --- | --- | --- |
| `PORT` | `8092` | 待受ポート |
| `DB_PATH` | `/app/data/x-rss-reader.db` | SQLite ファイル |
| `ROOT_PATH` | 空文字 | 例: `/x` |
| `DISABLE_SCHEDULER` | 未設定 | `1` で定期取得を停止 |
| `DISABLE_STARTUP_FETCH` | 未設定 | `1` で起動時取得を停止 |

## API

- `GET /healthz` → `{"status":"ok"}`
- `GET /api/bootstrap`
- `GET/POST /api/feeds`
- `PATCH/DELETE /api/feeds/{id}`
- `POST /api/feeds/{id}/refresh`
- `POST /api/refresh`
- `GET /api/timeline?feed_id=&q=&bookmarks=&limit=&cursor=`
- `POST /api/items/{id}/bookmark`
- `GET/PUT /api/settings`

## テスト

```bash
pytest -q
docker build -t x-rss-reader .
```
