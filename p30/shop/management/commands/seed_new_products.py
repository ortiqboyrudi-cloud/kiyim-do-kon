from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from shop.models import Category, Product


PRODUCTS = [
    ('qora-denim-shim', 'Qora denim shim', 'Shimlar', 35, 'S,M,L,XL', 'denim-jeans-front.webp', 'denim-jeans-back.webp'),
    ('kulrang-sport-shim', 'Kulrang sport shim', 'Shimlar', 30, 'S,M,L,XL', 'fleece-pants-front.webp', 'fleece-pants-back.webp'),
    ('qora-cargo-shim', 'Qora cargo shim', 'Shimlar', 34, 'S,M,L,XL', 'cargo-pants-front.webp', 'cargo-pants-back.webp'),
    ('p30-toqima-qalpoq', 'P-30 to‘qima qalpoq', 'Bosh kiyimlar', 15, 'S,M,L,XL', 'beanie.webp', None),
    ('p30-balaklava', 'P-30 balaklava', 'Bosh kiyimlar', 18, 'S,M,L,XL', 'balaclava.webp', None),
    ('p30-quloqli-qalpoq', 'P-30 quloqli qalpoq', 'Bosh kiyimlar', 25, 'S,M,L,XL', 'ushanka.webp', None),
    ('qora-qishki-botinka', 'Qora qishki botinka', 'Oyoq kiyimlar', 55, 'S,M,L,XL', 'winter-boots.webp', None),
    ('qora-treking-botinka', 'Qora treking botinka', 'Oyoq kiyimlar', 65, 'S,M,L,XL', 'hiking-boots.webp', None),
]


class Command(BaseCommand):
    help = 'Yangi shim, bosh kiyim va oyoq kiyimlarni do‘konga qo‘shadi'

    def handle(self, *args, **options):
        image_dir = Path(__file__).resolve().parents[3] / 'static' / 'products'
        created_count = 0

        for slug, name, category_name, price, sizes, front_name, back_name in PRODUCTS:
            front_path = image_dir / front_name
            back_path = image_dir / back_name if back_name else None
            if not front_path.is_file() or (back_path and not back_path.is_file()):
                raise CommandError(f'Mahsulot rasmi topilmadi: {front_name}')

            category, _ = Category.objects.get_or_create(
                slug=category_name.lower().replace(' ', '-'),
                defaults={'name': category_name},
            )
            product, created = Product.objects.update_or_create(
                slug=slug,
                defaults={
                    'category': category,
                    'name': name,
                    'description': 'P-30 yangi kolleksiyasi.',
                    'price': price,
                    'sizes': sizes,
                    'is_active': True,
                },
            )
            if created or not product.front_image:
                product.front_image.save(
                    front_name,
                    ContentFile(front_path.read_bytes()),
                    save=False,
                )
            if back_path and (created or not product.back_image):
                product.back_image.save(
                    back_path.name,
                    ContentFile(back_path.read_bytes()),
                    save=False,
                )
            product.save()
            created_count += int(created)

        self.stdout.write(self.style.SUCCESS(
            f'{len(PRODUCTS)} ta mahsulot tayyorlandi, yangidan qo‘shildi: {created_count}'
        ))
