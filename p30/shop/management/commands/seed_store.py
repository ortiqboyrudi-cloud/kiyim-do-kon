import base64
import ast
import json
import re
from pathlib import Path
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils.text import slugify

from shop.models import Category, Product


class Command(BaseCommand):
    help = 'P-30 demo mahsulotlarini HTML dizayndan bazaga yuklaydi'

    def handle(self, *args, **options):
        html_path = Path(__file__).resolve().parents[4] / 'p30.html'
        source = html_path.read_text(encoding='utf-8')

        real_match = re.search(r'const REAL=(\[.*?\]);', source, re.S)
        names_match = re.search(r'const NAMES=(\[.*?\]);', source, re.S)
        prices_match = re.search(r'const PRICES=(\[.*?\]);', source, re.S)
        if not (real_match and names_match and prices_match):
            self.stderr.write('Mahsulot ma’lumotlari topilmadi')
            return

        real = json.loads(real_match.group(1))
        names = ast.literal_eval(names_match.group(1))
        prices = json.loads(prices_match.group(1))
        category, _ = Category.objects.get_or_create(
            slug='kiyimlar',
            defaults={'name': 'Kiyimlar', 'order': 1},
        )

        for index, (item, name, price) in enumerate(zip(real, names, prices)):
            slug = f'{slugify(name) or "mahsulot"}-{index + 1}'
            product, created = Product.objects.get_or_create(
                slug=slug,
                defaults={
                    'category': category,
                    'name': name,
                    'description': 'P-30 o‘g‘il bolalar kolleksiyasi.',
                    'price': price,
                    'sizes': 'S,M,L,XL',
                    'is_active': True,
                },
            )
            if not created:
                continue

            for field_name, image_key in (('front_image', 'front'), ('back_image', 'back')):
                data_uri = item.get(image_key)
                if not data_uri:
                    continue
                encoded = data_uri.split(',', 1)[1]
                content = base64.b64decode(encoded)
                getattr(product, field_name).save(
                    f'p30-{index + 1}-{image_key}.webp',
                    ContentFile(content),
                    save=False,
                )
            product.save()

        self.stdout.write(self.style.SUCCESS(f'{len(real)} demo mahsulot tayyor'))
