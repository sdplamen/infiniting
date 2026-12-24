import io
from unittest import mock
from PIL import Image
from cloudinary import CloudinaryResource
from django.templatetags.static import static
from django.test import TestCase, Client
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from photos.models import Photo, Photographer, Group, Like, Comment, Rating

UserModel = get_user_model()

class PhotoUploadIntegrationTest(TestCase) :
    def setUp(self) :
        self.client = Client()
        self.user = UserModel.objects.create_user(
            username='testuser',
            password='testpassword123'
        )
        self.client.login(username='testuser', password='testpassword123')
        self.group = Group.objects.create(name='Test Group', author=self.user, is_approved=True)
        self.group.members.add(self.user)
        # never send test images to the real Cloudinary account
        patcher = mock.patch('cloudinary.models.uploader.upload_resource',
                             return_value=CloudinaryResource('photos/test', format='jpg', version=1,
                                                             type='upload', resource_type='image', metadata={}))
        self.upload = patcher.start()
        self.addCleanup(patcher.stop)

    def create_test_image(self) :
        image = Image.new('RGB', (100, 100), color='red')
        image_file = io.BytesIO()
        image.save(image_file, format='JPEG')
        image_file.seek(0)
        return SimpleUploadedFile('test_image.jpg', image_file.read(), content_type='image/jpeg')

    def test__photo_upload_success(self) :
        photographer = Photographer.objects.get(user=self.user)
        image = self.create_test_image()
        form_data = {'caption' :'Test photo caption', 'group' :self.group.id}
        response = self.client.post(reverse('photo-create'),{'image' :image, **form_data}, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, reverse('photo-home'))
        photo = Photo.objects.filter(author=photographer).first()
        self.assertIsNotNone(photo)
        self.assertEqual(photo.caption, 'Test photo caption')
        self.assertEqual(photo.group, self.group)
        self.upload.assert_called_once()
        self.assertEqual(photo.image.public_id, 'photos/test')

    def test__photo_upload__without_photographer_profile(self) :
        Photographer.objects.filter(user=self.user).delete()

        image = self.create_test_image()
        form_data = {'caption' :'Test photo caption', 'group' :self.group.id}
        response = self.client.post(reverse('photo-create'),{'image' :image, **form_data})

        self.assertFalse(Photo.objects.filter(caption='Test photo caption').exists())

    def test__photo_upload__unauthenticated(self) :
        self.client.logout()

        image = self.create_test_image()
        form_data = {'caption' :'Test photo caption', 'group' :self.group.id}

        response = self.client.post(reverse('photo-create'),{'image' :image, **form_data}, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertTrue('accounts/login' in response.request['PATH_INFO'])
        self.assertFalse(Photo.objects.filter(caption='Test photo caption').exists())

    def test__photo_upload__invalid_form(self) :
        form_data = {'caption' :'Test photo caption', 'group' :self.group.id}

        response = self.client.post(reverse('photo-create'), form_data)

        self.assertFalse(Photo.objects.filter(caption='Test photo caption').exists())

from PIL.TiffImagePlugin import IFDRational
from photos.exif import extract_exif


def jpeg_with_exif(gps=True):
    image = Image.new('RGB', (64, 48), color='blue')
    exif = image.getexif()
    exif[0x010F] = 'Canon'
    exif[0x0110] = 'Canon EOS R6'
    sub = exif.get_ifd(0x8769)
    sub[0x829A] = IFDRational(1, 250)    # ExposureTime
    sub[0x829D] = IFDRational(28, 10)    # FNumber
    sub[0x8827] = 400                    # ISO
    sub[0x920A] = IFDRational(50, 1)     # FocalLength
    sub[0xA434] = 'RF50mm F1.8 STM'      # LensModel
    sub[0x9003] = '2024:05:17 18:42:05'  # DateTimeOriginal
    if gps:
        exif.get_ifd(0x8825)[2] = (IFDRational(42, 1), IFDRational(41, 1), IFDRational(0, 1))
    buf = io.BytesIO()
    image.save(buf, format='JPEG', exif=exif)
    return buf.getvalue()


class ExifExtractionTest(TestCase):
    def test_reads_display_fields_and_drops_gps(self):
        self.assertEqual(extract_exif(io.BytesIO(jpeg_with_exif())), {
            'camera': 'Canon EOS R6',
            'lens': 'RF50mm F1.8 STM',
            'exposure': '1/250 s',
            'aperture': 'f/2.8',
            'iso': '400',
            'focal_length': '50 mm',
            'taken_at': '17.05.2024 18:42',
        })

    def test_image_without_exif_and_non_image(self):
        buf = io.BytesIO()
        Image.new('RGB', (10, 10)).save(buf, format='PNG')
        self.assertEqual(extract_exif(buf), {})
        self.assertEqual(extract_exif(io.BytesIO(b'not an image')), {})


@mock.patch('cloudinary.models.uploader.upload_resource',
            return_value=CloudinaryResource('photos/test', format='jpg', version=1,
                                            type='upload', resource_type='image', metadata={}))
class PhotoSaveExifTest(TestCase):
    def setUp(self):
        user = UserModel.objects.create_user(username='exifuser', password='pw-12345678')
        self.photographer = Photographer.objects.get_or_create(user=user)[0]

    def test_exif_saved_on_upload_and_shown(self, upload):
        upload_file = SimpleUploadedFile('p.jpg', jpeg_with_exif(), content_type='image/jpeg')
        photo = Photo.objects.create(author=self.photographer, image=upload_file)
        upload.assert_called_once()
        photo.refresh_from_db()
        self.assertEqual(photo.exif['camera'], 'Canon EOS R6')
        self.assertNotIn('gps', str(photo.exif).lower())

        page = self.client.get(reverse('photo-detail', kwargs={'pk': photo.pk}))
        self.assertContains(page, '<strong>Камера:</strong> Canon EOS R6', html=True)
        self.assertContains(page, '<strong>Експонация:</strong> 1/250 s', html=True)

    def test_saving_without_new_file_keeps_exif(self, upload):
        photo = Photo.objects.create(author=self.photographer,
                                     image=SimpleUploadedFile('p.jpg', jpeg_with_exif(), content_type='image/jpeg'))
        photo = Photo.objects.get(pk=photo.pk)
        photo.caption = 'edited'
        photo.save()
        self.assertEqual(upload.call_count, 1)
        self.assertEqual(Photo.objects.get(pk=photo.pk).exif['iso'], '400')


@mock.patch('cloudinary.models.uploader.upload_resource',
            return_value=CloudinaryResource('photos/test', format='jpg', version=1,
                                            type='upload', resource_type='image', metadata={}))
class StarRatingTest(TestCase):
    def setUp(self):
        owner = UserModel.objects.create_user(username='owner', password='pw-12345678')
        self.photo = Photo.objects.create(
            author=Photographer.objects.get_or_create(user=owner)[0],
            image=SimpleUploadedFile('p.jpg', jpeg_with_exif(gps=False), content_type='image/jpeg'))
        self.url = reverse('photo-detail', kwargs={'pk': self.photo.pk})
        self.rater = UserModel.objects.create_user(username='rater', password='pw-12345678')
        Photographer.objects.get_or_create(user=self.rater)

    def test_clicking_a_star_saves_and_lights_that_many(self, upload):
        self.client.force_login(self.rater)
        page = self.client.get(self.url)
        self.assertContains(page, 'class="star"', count=5)
        self.assertNotContains(page, 'is-on')

        self.client.post(reverse('photo-rate', kwargs={'pk': self.photo.pk}), {'score': '4'})
        self.assertEqual(self.photo.ratings.get().score, 4)
        page = self.client.get(self.url)
        self.assertContains(page, 'class="star is-on"', count=4)
        self.assertContains(page, 'title="Вашата оценка: 4"')

        # clicking another star changes the rating instead of adding one
        self.client.post(reverse('photo-rate', kwargs={'pk': self.photo.pk}), {'score': '2'})
        self.assertEqual(self.photo.ratings.get().score, 2)
        self.assertContains(self.client.get(self.url), 'class="star is-on"', count=2)

    def test_logged_out_sees_login_link(self, upload):
        page = self.client.get(self.url)
        self.assertContains(page, 'class="star-rating star-rating-static"')
        self.assertNotContains(page, 'name="score"')


class PhotoListTitleLinkTest(TestCase):
    def test_title_links_to_photo_detail(self):
        author = Photographer.objects.get_or_create(
            user=UserModel.objects.create_user(username='shooter', password='pw-12345678'))[0]
        photo = Photo.objects.create(author=author, image='dummy_image.jpg', caption='Залез')
        detail_url = reverse('photo-detail', kwargs={'pk': photo.pk})

        page = self.client.get(reverse('photo-home'))
        self.assertContains(page, f'<a href="{detail_url}" class="image-link"')
        self.assertNotContains(page, 'onclick="window.location.href')
        self.assertContains(page, f'<a href="{detail_url}" class="title-link"')
        self.assertContains(page, '<strong>Залез</strong>')
        self.assertNotContains(page, 'Виж детайли</a>')


class PhotoDetailLinksTest(TestCase):
    def setUp(self):
        author = Photographer.objects.get_or_create(
            user=UserModel.objects.create_user(username='snap', password='pw-12345678'))[0]
        self.photo = Photo.objects.create(author=author, image='dummy_image.jpg', caption='Мост')
        self.url = reverse('photo-detail', kwargs={'pk': self.photo.pk})

    def test_photo_is_a_link_to_full_size(self):
        page = self.client.get(self.url)
        self.assertContains(page, f'<a href="{reverse("photo-full-photo", args=[self.photo.pk])}" class="image-link"')
        self.assertNotContains(page, 'onclick="window.location.href')

    def test_logged_out_like_is_login_link(self):
        page = self.client.get(self.url)
        self.assertContains(page, f'<a href="{reverse("login")}" class="icon-like-toggle like-login-link"')
        self.assertNotContains(page, 'Влезте, за да харесате</a>')


class PhotoListOwnerIconsTest(TestCase):
    """Photo edit/delete icons live only on the photo page, not on photo cards."""
    def setUp(self):
        self.me = UserModel.objects.create_user(username='me-photo', password='pw-12345678')
        self.mine = Photo.objects.create(author=Photographer.objects.get_or_create(user=self.me)[0], image='dummy_image.jpg')

    def test_no_icons_on_list_cards_but_on_photo_page(self):
        self.client.force_login(self.me)
        edit_url = reverse("photo-edit", kwargs={"pk": self.mine.pk})
        self.assertNotContains(self.client.get(reverse('photo-home')), edit_url)
        page = self.client.get(reverse('photo-detail', kwargs={'pk': self.mine.pk}))
        self.assertContains(page, f'href="{edit_url}" class="owner-action owner-action-edit"')
        self.assertContains(page, f'href="{reverse("photo-delete", kwargs={"pk": self.mine.pk})}" class="owner-action owner-action-delete"')

from photos.models import Comment


class CommentDeleteTest(TestCase):
    def setUp(self):
        self.owner = UserModel.objects.create_user(username='p-owner', password='pw-12345678')
        self.writer = UserModel.objects.create_user(username='c-writer', password='pw-12345678')
        self.stranger = UserModel.objects.create_user(username='stranger', password='pw-12345678')
        self.photo = Photo.objects.create(author=Photographer.objects.get_or_create(user=self.owner)[0], image='dummy_image.jpg')
        Photographer.objects.get_or_create(user=self.writer)

    def _comment(self):
        return Comment.objects.create(user=self.writer, photo=self.photo, text='Хубаво!')

    def _url(self, comment):
        return reverse('photo-comment-delete', kwargs={'pk': self.photo.pk, 'comment_pk': comment.pk})

    def test_writer_and_photo_owner_can_delete(self):
        for user in (self.writer, self.owner):
            comment = self._comment()
            self.client.force_login(user)
            response = self.client.post(self._url(comment))
            self.assertRedirects(response, reverse('photo-detail', kwargs={'pk': self.photo.pk}))
            self.assertFalse(Comment.objects.filter(pk=comment.pk).exists())

    def test_others_get_403_and_get_is_refused(self):
        comment = self._comment()
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.post(self._url(comment)).status_code, 403)
        self.client.force_login(self.writer)
        self.assertEqual(self.client.get(self._url(comment)).status_code, 405)
        self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())

    def test_bin_shown_to_writer_and_owner_only(self):
        comment = self._comment()
        detail = reverse('photo-detail', kwargs={'pk': self.photo.pk})
        for user, visible in ((self.writer, True), (self.owner, True), (self.stranger, False)):
            self.client.force_login(user)
            (self.assertContains if visible else self.assertNotContains)(self.client.get(detail), self._url(comment))


class PhotoCommentFormLookTest(TestCase):
    def test_label_and_size_match_other_comment_forms(self):
        viewer = UserModel.objects.create_user(username='look', password='pw-12345678')
        photo = Photo.objects.create(author=Photographer.objects.get_or_create(user=viewer)[0], image='dummy_image.jpg')
        self.client.force_login(viewer)
        page = self.client.get(reverse('photo-detail', kwargs={'pk': photo.pk}))
        self.assertContains(page, '>Коментар:</label>')
        self.assertContains(page, 'rows="3"')


class BackLinksTest(TestCase):
    """Detail pages have no 'Към всички …' back links; form links are text links."""
    def test_no_back_links_on_photo_article_and_auction_pages(self):
        from datetime import timedelta
        from django.utils import timezone
        from articles.models import Article
        from auctions.models import Auction
        author = Photographer.objects.get_or_create(user=UserModel.objects.create_user(username='back', password='pw-12345678'))[0]
        photo = Photo.objects.create(author=author, image='dummy_image.jpg')
        article = Article.objects.create(title='т', content='с', author=author, is_approved=True)
        now = timezone.now()
        auction = Auction.objects.create(photo=photo, start_time=now, end_time=now + timedelta(days=1), starting_bid=1)
        for page_url, list_url, label in (
                (reverse('photo-detail', kwargs={'pk': photo.pk}), reverse('photo-home'), 'Към всички снимки'),
                (reverse('article-detail', kwargs={'pk': article.pk}), reverse('article-list'), 'Към всички статии'),
                (reverse('auction-detail', kwargs={'pk': auction.pk}), reverse('auction-list'), 'Към всички аукциони')):
            page = self.client.get(page_url)
            self.assertNotContains(page, label)  # removed: the bottom nav bar links to every list
            self.assertNotContains(page, 'class="back-link"')
            self.assertContains(page, f'href="{list_url}"')  # still reachable via the nav bar

    def test_cancel_is_a_text_link_on_edit_and_delete_pages(self):
        from articles.models import Article
        from groups.models import Group
        owner = UserModel.objects.create_user(username='canceller', password='pw-12345678')
        author = Photographer.objects.get_or_create(user=owner)[0]
        photo = Photo.objects.create(author=author, image='dummy_image.jpg')
        article = Article.objects.create(title='т', content='с', author=author, is_approved=True)
        group = Group.objects.create(name='Г', author=owner, is_approved=True)
        self.client.force_login(owner)
        pages = {
            'photo-edit': (photo.pk, 'photo-detail'), 'photo-delete': (photo.pk, 'photo-detail'),
            'article-edit': (article.pk, 'article-detail'), 'article-delete': (article.pk, 'article-detail'),
            'group-edit': (group.pk, 'group-detail'), 'group-delete': (group.pk, 'group-detail'),
            'user-profile-edit': (author.pk, 'user-profile-detail'), 'user-profile-delete': (author.pk, 'user-profile-detail'),
        }
        for name, (pk, back) in pages.items():
            page = self.client.get(reverse(name, kwargs={'pk': pk}))
            back_url = reverse(back, kwargs={'pk': pk})
            # icons only, text in the hover hint: ✓ save on edit pages, bin on delete pages, ✕ cancel on both
            if name.endswith('-edit'):
                self.assertContains(page, '<button type="submit" class="owner-action owner-action-save" title="Запази промените" aria-label="Запази промените"><i class="fas fa-check"></i></button>', html=True, msg_prefix=name)
            else:
                self.assertContains(page, '<button type="submit" class="owner-action owner-action-delete" title="Да, изтрий" aria-label="Да, изтрий"><i class="fas fa-trash-alt"></i></button>', html=True, msg_prefix=name)
            self.assertContains(page, f'<a href="{back_url}" class="owner-action owner-action-cancel" title="Откажи" aria-label="Откажи"><i class="fas fa-times"></i></a>', html=True, msg_prefix=name)
            self.assertNotContains(page, 'class="cancel-link"', msg_prefix=name)

    def test_comment_login_links_return_to_the_same_page(self):
        from datetime import timedelta
        from django.utils import timezone
        from urllib.parse import quote
        from articles.models import Article
        from auctions.models import Auction
        from groups.models import Group
        user = UserModel.objects.create_user(username='logger', password='pw-12345678')
        author = Photographer.objects.get_or_create(user=user)[0]
        photo = Photo.objects.create(author=author, image='dummy_image.jpg')
        now = timezone.now()
        pages = [
            reverse('photo-detail', kwargs={'pk': photo.pk}),
            reverse('article-detail', kwargs={'pk': Article.objects.create(title='т', content='с', author=author, is_approved=True).pk}),
            reverse('group-detail', kwargs={'pk': Group.objects.create(name='Г2', author=user, is_approved=True).pk}),
            reverse('auction-detail', kwargs={'pk': Auction.objects.create(photo=photo, start_time=now, end_time=now + timedelta(days=1), starting_bid=1).pk}),
            reverse('user-profile-detail', kwargs={'pk': author.pk}),
        ]
        for url in pages:
            login_url = f'{reverse("login")}?next={quote(url)}'
            page = self.client.get(url)
            self.assertContains(page, f'href="{login_url}" class="login-link"', msg_prefix=url)
            self.assertNotContains(page, 'class="custom-button small-text">Влезте', msg_prefix=url)

        # signing in through the link lands back on the page
        response = self.client.post(f'{reverse("login")}?next={quote(pages[0], safe="")}', {'username': 'logger', 'password': 'pw-12345678'})
        self.assertRedirects(response, pages[0])


class AddCommentTextButtonTest(TestCase):
    def test_add_comment_is_a_text_button(self):
        user = UserModel.objects.create_user(username='commenter', password='pw-12345678')
        photo = Photo.objects.create(author=Photographer.objects.get_or_create(user=user)[0], image='dummy_image.jpg')
        self.client.force_login(user)
        page = self.client.get(reverse('photo-detail', kwargs={'pk': photo.pk}))
        self.assertContains(page, '<button type="submit" class="text-button" title="Добави коментар" aria-label="Добави коментар"><i class="fas fa-paper-plane"></i></button>', html=True)
        self.assertNotContains(page, 'full-width">Добави коментар')


class CreateLinksAndButtonsTest(TestCase):
    def test_list_create_links_and_create_form_buttons(self):
        staff = UserModel.objects.create_user(username='creator', password='pw-12345678', is_staff=True)
        Photographer.objects.get_or_create(user=staff)
        self.client.force_login(staff)
        for list_name, create_name, label in (('photo-home', 'photo-create', 'Качи снимка'),
                                              ('article-list', 'article-create', 'Създай нова статия'),
                                              ('group-list', 'group-create', 'Създай нова група')):
            page = self.client.get(reverse(list_name))
            self.assertContains(page, f'href="{reverse(create_name)}" class="create-link"', msg_prefix=list_name)
            self.assertContains(page, label, msg_prefix=list_name)
            self.assertContains(page, f'{label}<span class="current-user-name"> като <strong>creator</strong></span>', msg_prefix=list_name)
        page = self.client.get(reverse('essay-list'))
        self.assertContains(page, 'Създай ново есе<span class="current-user-name"> като <strong>creator</strong></span>')
        for create_name, label in (('photo-create', 'Качи снимка'), ('article-create', 'Публикувай статията'),
                                   ('group-create', 'Създай група'), ('auction-create', 'Създай аукциона')):
            page = self.client.get(reverse(create_name))
            self.assertContains(page, 'class="text-button text-button-success"', msg_prefix=create_name)
            self.assertContains(page, f'{label}</button>', msg_prefix=create_name)
            self.assertNotContains(page, 'custom-button-primary full-width', msg_prefix=create_name)


class PhotoCardAuthorLabelTest(TestCase):
    def test_author_label_on_picture_and_no_upload_date(self):
        from groups.models import Group
        user = UserModel.objects.create_user(username='labelled', password='pw-12345678')
        profile = Photographer.objects.get_or_create(user=user)[0]
        group = Group.objects.create(name='Етикет', author=user, is_approved=True)
        Photo.objects.create(author=profile, image='dummy_image.jpg', caption='Залез', group=group)
        label = (f'<a href="{reverse("user-profile-detail", kwargs={"pk": profile.pk})}" class="photo-author" title="Автор">'
                 '<i class="fas fa-camera me-1"></i>labelled</a>')
        for url in (reverse('photo-home'), reverse('group-detail', kwargs={'pk': group.pk})):
            page = self.client.get(url)
            self.assertContains(page, label, html=True, msg_prefix=url)
            self.assertNotContains(page, 'Качено на', msg_prefix=url)
            self.assertNotContains(page, 'Автор: <a', msg_prefix=url)


class LightboxTest(TestCase):
    """The full-photo page is the dark-room lightbox: neighbours in feed order, Esc target."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        author = Photographer.objects.get_or_create(
            user=UserModel.objects.create_user(username='lb', password='pw-12345678'))[0]
        now = timezone.now()
        # feed order (newest first): newest, middle, oldest
        self.oldest, self.middle, self.newest = [
            Photo.objects.create(author=author, image=f'photos/p{i}', caption=f'p{i}') for i in range(3)]
        for photo, age in ((self.oldest, 3), (self.middle, 2), (self.newest, 1)):
            Photo.objects.filter(pk=photo.pk).update(uploaded_at=now - timedelta(hours=age))

    def url(self, photo, back=None):
        url = reverse('photo-full-photo', kwargs={'pk': photo.pk})
        return f'{url}?back={back}' if back else url

    def test_neighbours_follow_feed_order(self):
        page = self.client.get(self.url(self.middle))
        self.assertEqual(page.context['prev_url'], self.url(self.newest))
        self.assertEqual(page.context['next_url'], self.url(self.oldest))
        self.assertEqual((page.context['position'], page.context['total']), (2, 3))
        self.assertContains(page, f'data-prev-url="{self.url(self.newest)}"')
        self.assertContains(page, f'data-next-url="{self.url(self.oldest)}"')
        self.assertContains(page, 'class="lb-control lb-nav lb-prev"')
        self.assertContains(page, static('js/lightbox.js'))

    def test_ends_have_no_prev_or_next(self):
        first = self.client.get(self.url(self.newest))
        self.assertEqual(first.context['prev_url'], '')
        self.assertNotContains(first, 'lb-prev')
        last = self.client.get(self.url(self.oldest))
        self.assertEqual(last.context['next_url'], '')
        self.assertNotContains(last, 'lb-next')

    def test_same_upload_time_is_ordered_by_id(self):
        Photo.objects.update(uploaded_at=self.newest.uploaded_at)
        page = self.client.get(self.url(self.middle))
        # newest pk first, as in the feed's tie-break
        self.assertEqual(page.context['prev_url'], self.url(self.newest))
        self.assertEqual(page.context['next_url'], self.url(self.oldest))

    def test_esc_goes_to_photo_detail_by_default(self):
        page = self.client.get(self.url(self.middle))
        self.assertEqual(page.context['close_url'], reverse('photo-detail', kwargs={'pk': self.middle.pk}))

    def test_back_is_kept_while_browsing(self):
        page = self.client.get(self.url(self.middle, back='/auctions/7/'))
        self.assertEqual(page.context['close_url'], '/auctions/7/')
        self.assertEqual(page.context['next_url'], f"{reverse('photo-full-photo', kwargs={'pk': self.oldest.pk})}?back=%2Fauctions%2F7%2F")

    def test_offsite_back_is_ignored(self):
        for back in ('https://evil.example/', '//evil.example/', 'javascript:alert(1)'):
            page = self.client.get(reverse('photo-full-photo', kwargs={'pk': self.middle.pk}), {'back': back})
            self.assertEqual(page.context['close_url'], reverse('photo-detail', kwargs={'pk': self.middle.pk}))
            self.assertNotIn('evil', page.context['next_url'])


class PhotoCountsTest(TestCase):
    """Photo.objects.with_counts() must match the real counts (it replaces photo.likes.count etc.)."""

    def test_counts_match_and_do_not_multiply(self):
        owner = UserModel.objects.create_user(username='c-owner', password='pw-12345678')
        busy = Photo.objects.create(author=owner.photographer, image='photos/busy', caption='busy')
        quiet = Photo.objects.create(author=owner.photographer, image='photos/quiet', caption='quiet')
        for i in range(3):
            fan = UserModel.objects.create_user(username=f'c-fan{i}', password='pw-12345678')
            Like.objects.create(user=fan, photo=busy)
            Rating.objects.create(user=fan.photographer, photo=busy, score=2 + i)   # 2, 3, 4
            Comment.objects.create(user=fan, photo=busy, text='a')
            Comment.objects.create(user=fan, photo=busy, text='b')

        photos = {p.caption: p for p in Photo.objects.for_cards().with_counts()}
        b, q = photos['busy'], photos['quiet']
        # 3 likes × 6 comments × 3 ratings would give 54 if the counts were joined
        self.assertEqual((b.likes_count, b.comments_count, b.ratings_count, b.average_rating), (3, 6, 3, 3.0))
        self.assertEqual((q.likes_count, q.comments_count, q.ratings_count, q.average_rating), (0, 0, 0, None))

    def test_profile_and_photo_pages_show_the_counts(self):
        owner = UserModel.objects.create_user(username='c-owner', password='pw-12345678')
        photo = Photo.objects.create(author=owner.photographer, image='photos/p', caption='p')
        for i in range(2):
            fan = UserModel.objects.create_user(username=f'c-fan{i}', password='pw-12345678')
            Like.objects.create(user=fan, photo=photo)
            Rating.objects.create(user=fan.photographer, photo=photo, score=5)
        Comment.objects.create(user=owner, photo=photo, text='x')

        profile = self.client.get(reverse('user-profile-detail', kwargs={'pk': owner.photographer.pk}))
        self.assertContains(profile, '<span class="likes-count"><i class="bi bi-hand-thumbs-up-fill"></i> 2</span>', html=True)
        self.assertContains(profile, '<span class="comments-count"><i class="fas fa-comment"></i> 1</span>', html=True)
        self.assertContains(profile, '2 оценки')
        detail = self.client.get(reverse('photo-detail', kwargs={'pk': photo.pk}))
        self.assertContains(detail, '<span class="like-count">2</span>', html=True)
        self.assertContains(detail, '<span class="rating-count" title="Брой оценки">2</span>', html=True)


class HtmxTest(TestCase):
    """Likes, ratings, comments and the feed answer HTMX with a partial and plain posts with a redirect."""
    HX = {'HTTP_HX_REQUEST': 'true'}

    def setUp(self):
        self.owner = UserModel.objects.create_user(username='hx-owner', password='pw-12345678')
        self.fan = UserModel.objects.create_user(username='hx-fan', password='pw-12345678')
        self.photo = Photo.objects.create(author=self.owner.photographer, image='photos/hx', caption='hx')
        self.client.force_login(self.fan)

    def url(self, name, **kwargs):
        return reverse(name, kwargs={'pk': self.photo.pk, **kwargs})

    def assertPartial(self, response, root_id):
        """A bare fragment whose outermost element is the one HTMX swaps out."""
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertRegex(html, rf'^\s*<div id="{root_id}"')
        self.assertNotIn('<html', html)

    def test_photo_page_wires_htmx(self):
        page = self.client.get(self.url('photo-detail'))
        self.assertContains(page, 'htmx.org@2.0.4')
        self.assertContains(page, f'hx-post="{self.url("photo-like")}"')
        self.assertContains(page, f'hx-post="{self.url("photo-rate")}"')
        self.assertContains(page, f'hx-post="{self.url("photo-comment")}"')

    def test_like_and_unlike_return_the_button(self):
        response = self.client.post(self.url('photo-like'), **self.HX)
        self.assertPartial(response, 'photo-like')
        self.assertContains(response, '<span class="like-count">1</span>', html=True)
        self.assertContains(response, 'aria-pressed="true"')
        self.assertContains(response, f'hx-post="{self.url("photo-unlike")}"')

        response = self.client.post(self.url('photo-unlike'), **self.HX)
        self.assertContains(response, '<span class="like-count">0</span>', html=True)
        self.assertContains(response, 'aria-pressed="false"')
        self.assertFalse(Like.objects.exists())

    def test_like_without_javascript_redirects_and_get_is_refused(self):
        self.assertRedirects(self.client.post(self.url('photo-like')), self.url('photo-detail'))
        self.assertEqual(Like.objects.count(), 1)
        self.assertEqual(self.client.get(self.url('photo-like')).status_code, 405)

    def test_rating_returns_the_stars(self):
        response = self.client.post(self.url('photo-rate'), {'score': '3'}, **self.HX)
        self.assertPartial(response, 'photo-rating')
        self.assertContains(response, 'class="star is-on"', count=3)
        self.assertContains(response, '<span class="rating-count" title="Брой оценки">1</span>', html=True)
        response = self.client.post(self.url('photo-rate'), {'score': '9'}, **self.HX)   # invalid: unchanged stars
        self.assertContains(response, 'class="star is-on"', count=3)

    def test_comment_add_shows_it_and_clears_the_form(self):
        response = self.client.post(self.url('photo-comment'), {'text': 'Силна светлина'}, **self.HX)
        self.assertPartial(response, 'photo-comments')
        self.assertContains(response, 'Коментари (1)')
        self.assertContains(response, 'Силна светлина')
        self.assertNotContains(response, '>Силна светлина</textarea>')

    def test_empty_comment_keeps_the_form_with_an_error(self):
        response = self.client.post(self.url('photo-comment'), {'text': ''}, **self.HX)
        self.assertPartial(response, 'photo-comments')
        self.assertContains(response, 'class="errorlist"')
        self.assertFalse(Comment.objects.exists())

    def test_comment_delete_returns_the_list(self):
        comment = Comment.objects.create(user=self.fan, photo=self.photo, text='махни ме')
        response = self.client.post(self.url('photo-comment-delete', comment_pk=comment.pk), **self.HX)
        self.assertPartial(response, 'photo-comments')
        self.assertContains(response, 'Коментари (0)')
        self.assertFalse(Comment.objects.exists())

        other = Comment.objects.create(user=self.owner, photo=self.photo, text='не е твой')
        self.client.force_login(UserModel.objects.create_user(username='hx-stranger', password='pw-12345678'))
        response = self.client.post(self.url('photo-comment-delete', comment_pk=other.pk), **self.HX)
        self.assertEqual(response.status_code, 403)


class FeedPaginationTest(TestCase):
    """The home feed shows 5 photos per page with numbered page links."""

    def setUp(self):
        owner = UserModel.objects.create_user(username='feed-owner', password='pw-12345678')
        self.photos = [Photo.objects.create(author=owner.photographer, image=f'photos/f{i}', caption=f'кадър {i}')
                       for i in range(12)]   # 5 per page: pages 1, 2, 3

    def test_first_page_has_five_photos_and_page_links(self):
        page = self.client.get(reverse('photo-home'))
        self.assertContains(page, 'class="photo-grid-container"', count=5)
        self.assertContains(page, 'href="?page=2"')
        self.assertContains(page, 'Страница 1 от 3')
        self.assertNotContains(page, 'hx-get="?page=')                 # no infinite scroll

    def test_htmx_request_still_gets_one_full_page(self):
        page = self.client.get(reverse('photo-home'), {'page': 2}, HTTP_HX_REQUEST='true')
        self.assertContains(page, '<html')
        self.assertContains(page, 'class="photo-grid-container"', count=5)

    def test_last_page(self):
        page = self.client.get(reverse('photo-home'), {'page': 3})
        self.assertContains(page, 'class="photo-grid-container"', count=2)
        self.assertContains(page, 'Страница 3 от 3')
        self.assertContains(page, 'aria-current="page">3<')


class SavedPhotosAreLikesTest(TestCase):
    """Liking a photo saves it: the saved-photos page lists the user's likes."""
    HX = {'HTTP_HX_REQUEST': 'true'}

    def setUp(self):
        self.owner = UserModel.objects.create_user(username='bm-owner', password='pw-12345678')
        self.reader = UserModel.objects.create_user(username='bm-reader', password='pw-12345678')
        self.photos = [Photo.objects.create(author=self.owner.photographer, image=f'photos/b{i}', caption=f'кадър {i}')
                       for i in range(7)]
        self.photo = self.photos[0]
        self.client.force_login(self.reader)

    def url(self, name, photo=None):
        return reverse(name, kwargs={'pk': (photo or self.photo).pk})

    def test_no_separate_save_button_on_photo_page(self):
        page = self.client.get(self.url('photo-detail'))
        self.assertNotContains(page, 'photo-bookmark')
        self.assertNotContains(page, 'bookmark-button')
        self.assertContains(page, f'hx-post="{self.url("photo-like")}"')

    def test_liking_saves_and_unliking_removes(self):
        self.client.post(self.url('photo-like'), **self.HX)
        page = self.client.get(reverse('photo-saved'))
        self.assertContains(page, 'кадър 0')
        self.client.post(self.url('photo-unlike'), **self.HX)
        self.assertNotContains(self.client.get(reverse('photo-saved')), 'кадър 0')

    def test_saved_page_is_private_newest_first_and_paginated(self):
        for photo in self.photos:                                           # liked 0..6, newest is 6
            Like.objects.create(user=self.reader, photo=photo)
        Like.objects.create(user=self.owner, photo=self.photos[1])         # someone else's

        page = self.client.get(reverse('photo-saved'))
        self.assertContains(page, 'Любими снимки на bm-reader')
        self.assertContains(page, 'class="photo-grid-container"', count=5)
        titles = [f'кадър {i}' for i in (6, 5, 4, 3, 2)]
        self.assertEqual([t for t in titles if t in page.content.decode()], titles)
        self.assertContains(page, 'href="?page=2"')
        self.assertContains(page, f'hx-post="{self.url("photo-unlike", self.photos[6])}"')
        self.assertContains(page, 'name="next" value="saved"', count=5)

        second = self.client.get(reverse('photo-saved'), {'page': 2})
        self.assertContains(second, 'class="photo-grid-container"', count=2)
        self.assertContains(second, 'Страница 2 от 2')

        self.client.force_login(self.owner)
        mine = self.client.get(reverse('photo-saved'))
        self.assertContains(mine, 'class="photo-grid-container"', count=1)

    def test_removing_from_saved_page_unlikes(self):
        Like.objects.create(user=self.reader, photo=self.photo)
        part = self.client.post(self.url('photo-unlike'), {'next': 'saved'}, **self.HX)
        self.assertEqual((part.status_code, part.content), (200, b''))     # the card swaps itself out
        self.assertFalse(Like.objects.exists())
        Like.objects.create(user=self.reader, photo=self.photo)
        self.assertRedirects(self.client.post(self.url('photo-unlike'), {'next': 'saved'}), reverse('photo-saved'))
        self.assertFalse(Like.objects.exists())

    def test_logged_out_redirects_to_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(reverse('photo-saved')), f"{reverse('login')}?next={reverse('photo-saved')}")

    def test_empty_saved_page_and_nav_link(self):
        page = self.client.get(reverse('photo-saved'))
        self.assertContains(page, 'Все още нямате любими снимки.')
        self.assertContains(page, f'href="{reverse("photo-saved")}" title="Любими снимки на bm-reader"')
        self.client.logout()
        self.assertNotContains(self.client.get(reverse('photo-home')), reverse('photo-saved'))
