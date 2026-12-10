$ git clone https://github.com/Vikhthor/trakla.git
$ uv venv
$ source .venv/bin/activate
$ uv sync

# Install wkhtmltopdf. See https://github.com/wkhtmltopdf/packaging/releases for supported release
$ sudo apt install -y fontconfig libxrender1 xfonts-75dpi xfonts-base wget
$ wget https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-3/wkhtmltox_0.12.6.1-3.jammy_amd64.deb


# For dev
$ uv run fastapi dev # OR fastapi dev

# For Prod
$ uv run fastapi run --port 8080 # OR fastapi run --port 8080