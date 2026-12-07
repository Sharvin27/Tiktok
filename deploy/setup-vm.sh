#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 22.04/24.04 VM (tested target: Oracle Cloud Ampere A1, 4 OCPU, 24 GB).
#
#   curl -fsSL https://raw.githubusercontent.com/Sharvin27/Tiktok/main/deploy/setup-vm.sh | bash -s -- reelpulse.example.com
#
# Installs Docker, opens 80/443, clones the repo, downloads KuaiRec, trains the model and starts
# the stack with HTTPS on the given domain.
set -euo pipefail

DOMAIN="${1:?usage: setup-vm.sh <domain>}"
REPO="${REPO:-https://github.com/Sharvin27/Tiktok.git}"
DIR="${DIR:-$HOME/reelpulse}"
# A private repo needs a token: REPO=https://<token>@github.com/Sharvin27/Tiktok.git

if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi

# Oracle images ship with iptables rules that drop inbound traffic; open the web ports.
if command -v iptables >/dev/null; then
  for p in 80 443; do
    sudo iptables -C INPUT -p tcp --dport "$p" -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 6 -p tcp --dport "$p" -j ACCEPT
  done
  sudo sh -c 'command -v netfilter-persistent >/dev/null && netfilter-persistent save' || true
fi

sudo apt-get update -qq && sudo apt-get install -y -qq unzip curl git >/dev/null
[ -d "$DIR" ] || git clone "$REPO" "$DIR"
cd "$DIR"

if [ ! -f .env ]; then
  cp .env.example .env
  rand() { head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24; }
  key="$(rand)"
  sed -i "s/^CLICKHOUSE_PASSWORD=.*/CLICKHOUSE_PASSWORD=$(rand)/" .env
  sed -i "s/^COLLECTOR_API_KEYS=.*/COLLECTOR_API_KEYS=$key/; s/^SIM_API_KEY=.*/SIM_API_KEY=$key/" .env
  sed -i "s/^SITE_ADDRESS=.*/SITE_ADDRESS=$DOMAIN/" .env
  sed -i "s/^GRAFANA_PASSWORD=.*/GRAFANA_PASSWORD=$(rand)/; s/^AIRFLOW_ADMIN_PASSWORD=.*/AIRFLOW_ADMIN_PASSWORD=$(rand)/" .env
  sed -i "s/^AIRFLOW_SECRET_KEY=.*/AIRFLOW_SECRET_KEY=$(rand)/" .env
fi

C="sudo docker compose -f docker-compose.yml -f deploy/compose.prod.yml"
./scripts/get-data.sh
$C build
$C --profile jobs run --rm prep
$C --profile jobs run --rm trainer
$C up -d
$C --profile jobs run --rm recs || echo "recommendations skipped"
echo "ReelPulse is starting at https://$DOMAIN (certificate issuance can take a minute)"
