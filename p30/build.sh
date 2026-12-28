#!/usr/bin/env bash
set -e

pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py seed_store
python manage.py seed_new_products
python manage.py collectstatic --noinput
