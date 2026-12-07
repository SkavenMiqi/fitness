"""Capture a full-size photo using Android's camera and a temporary MediaStore URI."""

from uuid import uuid4


def copy_android_uri(activity, uri, target, maximum):
    """Copy through Java channels rather than passing a Python buffer to pyjnius."""
    from jnius import autoclass

    stream = activity.getContentResolver().openInputStream(uri)
    try:
        source = autoclass('java.nio.channels.Channels').newChannel(stream)
        output = autoclass('java.io.FileOutputStream')(str(target))
        try:
            channel, total = output.getChannel(), 0
            while count := channel.transferFrom(source, total, 65536):
                total += count
                if total > maximum:
                    raise ValueError('附件超过大小限制')
        finally:
            output.close()
    finally:
        stream.close()


class AndroidCamera:
    REQUEST = 8105

    def __init__(self):
        self.uri = None

    def open(self, activity):
        from jnius import autoclass, cast

        if self.uri is not None:
            return
        if autoclass('android.os.Build$VERSION').SDK_INT < 29:
            raise RuntimeError('拍照需要 Android 10 或以上，可先用系统相机拍摄，再从相册选择')
        resolver = activity.getContentResolver()
        values = autoclass('android.content.ContentValues')()
        values.put('_display_name', f'Fitness-{uuid4().hex}.jpg')
        values.put('mime_type', 'image/jpeg')
        media = autoclass('android.provider.MediaStore$Images$Media')
        self.uri = resolver.insert(media.EXTERNAL_CONTENT_URI, values)
        try:
            if self.uri is None:
                raise RuntimeError('无法创建照片')
            intent = autoclass('android.content.Intent')('android.media.action.IMAGE_CAPTURE')
            intent.putExtra('output', cast('android.os.Parcelable', self.uri))
            intent.setClipData(autoclass('android.content.ClipData').newRawUri('photo', self.uri))
            intent.addFlags(3)
            activity.startActivityForResult(intent, self.REQUEST)
        except Exception:
            self.clear(activity)
            raise

    def clear(self, activity):
        uri, self.uri = self.uri, None
        if uri is not None:
            try:
                activity.getContentResolver().delete(uri, None, None)
            except Exception:
                pass
