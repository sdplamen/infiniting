"""Saved photos are now the photos a user liked: turn every bookmark into a
like (keeping when it was saved), then drop the Bookmark table."""

from django.db import migrations


def bookmarks_to_likes(apps, schema_editor):
    Bookmark = apps.get_model('photos', 'Bookmark')
    Like = apps.get_model('photos', 'Like')
    liked = set(Like.objects.values_list('user_id', 'photo_id'))
    for bookmark in Bookmark.objects.all().iterator():
        if (bookmark.user_id, bookmark.photo_id) in liked:
            continue  # already liked: keep that like as it is
        like = Like.objects.create(user_id=bookmark.user_id, photo_id=bookmark.photo_id)
        # created_at is auto_now_add, so set the bookmark's date afterwards;
        # the saved-photos page orders by it
        Like.objects.filter(pk=like.pk).update(created_at=bookmark.created_at)


class Migration(migrations.Migration):

    dependencies = [
        ('photos', '0003_bookmark'),
    ]

    operations = [
        # reversing recreates an empty Bookmark table; the copied likes stay
        migrations.RunPython(bookmarks_to_likes, migrations.RunPython.noop),
        migrations.DeleteModel(name='Bookmark'),
    ]
