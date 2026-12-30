import base64
from contextlib import closing
import unittest

import app
import photos
from test_coach_verification import AFFILIATION, PASSWORD, TrackerTestCase


def segment(code, content):
    return bytes((0xFF, code)) + (len(content) + 2).to_bytes(2) + content


def jpeg(width=800, height=600, scan=b'\x12\xff\x00\x34\xff\xd0\x56', extra=b'', trailing=b''):
    frame = segment(0xC0, b'\x08' + height.to_bytes(2) + width.to_bytes(2) + b'\x01\x01\x11\x00')
    return (b'\xff\xd8' + extra + segment(0xDB, bytes(65)) + frame + segment(0xDA, b'\x01\x01\x00\x00\x3f\x00')
            + scan + b'\xff\xd9' + trailing)


def encoded(image):
    return base64.b64encode(image).decode()


class PhotoTest(unittest.TestCase):
    def test_metadata_and_trailing_data_are_removed(self):
        extra = (segment(0xE0, b'JFIF\0' + bytes(9)) + segment(0xE1, b'Exif\0\0GPS-LOCATION')
                 + segment(0xED, b'CAPTION') + segment(0xFE, b'COMMENT'))
        cleaned = photos.clean(encoded(jpeg(extra=extra, trailing=b'HIDDEN')))
        self.assertEqual(cleaned, jpeg())

    def test_invalid_photos_are_rejected(self):
        broken = [None, 5, '', 'not base64!', encoded(b'\x89PNG\r\n\x1a\n'), encoded(b'<svg/>'), encoded(b'\xff\xd8\xff\xd9'),
                  encoded(jpeg()[:-2]), encoded(jpeg()[:60]), encoded(b'\xff\xd8' + segment(0xDB, bytes(65)) + b'\xff\xd9'),
                  encoded(jpeg(width=photos.MAX_EDGE + 1)), encoded(jpeg(height=photos.MIN_EDGE - 1)),
                  encoded(jpeg(scan=bytes(photos.MAX_BYTES)))]
        for value in broken:
            with self.subTest(value=str(value)[:20]), self.assertRaises(ValueError):
                photos.clean(value)


class ActionPhotoTest(TrackerTestCase):
    def test_photo_can_be_saved_replaced_and_removed(self):
        athlete = self.athlete()
        self.assertIsNone(self.state(athlete)['action_photo_url'])
        profile = self.state(athlete)['data']
        self.request('save', {**profile, 'name': 'Changed', 'action_photo': 'invalid'}, athlete, 400)
        self.assertEqual(self.state(athlete)['data']['name'], profile['name'])

        self.request('save', {**profile, 'action_photo': encoded(jpeg())}, athlete)
        url = self.state(athlete)['action_photo_url']
        path = url.removeprefix('/api/')
        self.assertEqual(self.request(path)[1], jpeg())
        self.request('save', profile, athlete)
        self.assertEqual(self.state(athlete)['action_photo_url'], url)

        self.request('save', {**profile, 'action_photo': encoded(jpeg(width=900))}, athlete)
        new_path = self.state(athlete)['action_photo_url'].removeprefix('/api/')
        self.assertNotEqual(new_path, path)
        self.request(path, status=404)
        self.request('save', {**profile, 'action_photo': None}, athlete)
        self.assertIsNone(self.state(athlete)['action_photo_url'])
        self.request(new_path, status=404)

    def test_photo_follows_full_application_sharing(self):
        athlete = self.athlete()
        _, invitation = self.request('issue-coach-code', AFFILIATION, self.admin)
        _, coach = self.request('register-coach', {'email': AFFILIATION['email'], 'code': invitation['code'], 'password': PASSWORD})
        coach = coach['session']
        program, = self.state(athlete)['programs']
        profile = {**self.state(athlete)['data'], 'discover': True, 'search_visible': ['marks']}
        self.request('save', {**profile, 'action_photo': encoded(jpeg())}, athlete)
        self.assertNotIn('action-photo', str(self.state(coach)))

        self.request('submit', {'id': program['id'], 'confirm_full_profile': True}, athlete)
        submission, = self.state(coach)['submissions']
        self.assertEqual(submission['action_photo_url'], self.state(athlete)['action_photo_url'])
        self.assertNotIn('action-photo', str(self.state(coach)['athletes']))
        self.request('review', {'id': submission['id'], 'review': 'Interested'}, coach)
        self.request('save', {**profile, 'action_photo': encoded(jpeg(width=900))}, athlete)
        self.assertTrue(self.state(coach)['submissions'][0]['needs_review'])

        with closing(app.connect()) as db, db:
            db.execute('UPDATE submissions SET full_profile = 0')
        self.assertNotIn('action-photo', str(self.state(coach)))
        self.request('save', {'action_photo': encoded(jpeg())}, '', 403)


if __name__ == '__main__':
    unittest.main()
