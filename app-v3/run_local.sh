#!/usr/bin/env bash
# CX PULSE en local, données fictives uniquement : http://127.0.0.1:8100
cd "$(dirname "$0")"
export CXP_DATA="$PWD/mock_data/fictif" CXP_STATE="$PWD/mock_data/etat_fictif" CXP_TILES=1 AWS_REGION="${AWS_REGION:-eu-north-1}" PYTHONUTF8=1
exec "${PYTHON:-python}" -m uvicorn api.main:app --host 127.0.0.1 --port 8100 --log-level warning
