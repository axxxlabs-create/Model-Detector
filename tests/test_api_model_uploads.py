"""Model contacts and trusted reference-photo uploads over the real HTTP API."""

import json
import os
from pathlib import Path
import time
import unittest
from unittest import mock

import test_api
from test_recognition import DeterministicAnalyzer


class ModelUploadAPITests(unittest.TestCase):
    setUp = test_api.HTTPTests.setUp
    tearDown = test_api.HTTPTests.tearDown
    request = test_api.HTTPTests.request
    login = test_api.HTTPTests.login
    create_model = test_api.HTTPTests.create_model
    import_image = test_api.HTTPTests.import_image

    def wait_analysis(self):
        deadline = time.monotonic() + 15
        while self.app.analysis_pending and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertFalse(self.app.analysis_pending)

    def upload(self, model_id, color='red', options='assign=1&enroll=1'):
        status, data, _ = self.request('POST', f'/api/models/{model_id}/photos?{options}',
                                     raw=test_api.image_bytes(color), headers={'Content-Type': 'image/png', 'X-Filename': 'reference.png'})
        self.assertIn(status, (200, 201), data)
        self.wait_analysis()
        return data

    def test_model_contacts_aliases_create_edit_export_and_preserve_primary_name(self):
        self.login()
        model = self.create_model(name='Primary model', phone_numbers=[' +1 (555) 010-1234 ext. 9 ', '+44 20 7946 0958'],
                                  email_addresses=['Person@Example.com', 'person@example.com'], aliases=['Alternate Name', 'alternate name', '另一个名字'])
        self.assertEqual(model['phone_numbers'], ['+1 (555) 010-1234 ext. 9', '+44 20 7946 0958'])
        self.assertEqual(model['email_addresses'], ['Person@Example.com'])
        self.assertEqual(model['aliases'], ['Alternate Name', '另一个名字'])
        self.assertEqual(model['collection_name'], 'Primary model')
        self.assertEqual(model['default_query'], 'Primary model')
        status, updated, _ = self.request('PATCH', f"/api/models/{model['id']}", {'aliases': ['Revised alias']})
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated['model']['phone_numbers'], model['phone_numbers'])
        self.assertEqual(updated['model']['email_addresses'], model['email_addresses'])
        self.assertEqual(updated['model']['aliases'], ['Revised alias'])
        exported = self.request('GET', '/api/export/catalog')[1]['models'][0]
        self.assertEqual(exported['phone_numbers'], model['phone_numbers'])
        self.assertEqual(exported['aliases'], ['Revised alias'])
        self.request('PATCH', f"/api/models/{model['id']}", {'phone_numbers': [], 'email_addresses': [], 'aliases': []})
        updated = self.request('GET', f"/api/models/{model['id']}")[1]['model']
        self.assertEqual((updated['phone_numbers'], updated['email_addresses'], updated['aliases']), ([], [], []))

    def test_contact_validation_is_atomic_and_old_payloads_get_empty_lists(self):
        self.login()
        model = self.create_model()
        self.assertEqual((model['phone_numbers'], model['email_addresses'], model['aliases']), ([], [], []))
        for changes in ({'email_addresses': ['not-an-email']}, {'email_addresses': ['x@y\r\nInjected']},
                        {'phone_numbers': ['no digits']}, {'aliases': 'not-an-array'},
                        {'aliases': ['x'*201]}, {'phone_numbers': ['123']*51}):
            status, _, _ = self.request('PATCH', f"/api/models/{model['id']}", {'name': 'Must not be saved', **changes})
            self.assertEqual(status, 400, changes)
        self.assertEqual(self.request('GET', f"/api/models/{model['id']}")[1]['model']['name'], model['name'])

    def test_social_accounts_allow_multiple_per_platform_edit_remove_and_export(self):
        self.login()
        accounts = [{'platform': 'Instagram', 'username': '@first'},
                    {'platform': 'Instagram', 'username': '@second'},
                    {'platform': 'Mastodon', 'username': '@model@example.social'},
                    {'platform': 'Custom platform', 'username': 'custom.name'}]
        model = self.create_model(social_accounts=accounts + [{'platform': 'instagram', 'username': '@first'}])
        self.assertEqual(model['social_accounts'], accounts)
        self.request('PATCH', f"/api/models/{model['id']}", {'notes': 'Keep my accounts'})
        current = self.request('GET', f"/api/models/{model['id']}")[1]['model']
        self.assertEqual(current['social_accounts'], accounts)
        revised = [{'platform': 'Instagram', 'username': ' @renamed '}, accounts[2]]
        status, edited, _ = self.request('PATCH', f"/api/models/{model['id']}", {'social_accounts': revised})
        self.assertEqual(status, 200, edited)
        self.assertEqual(edited['model']['social_accounts'], [{'platform': 'Instagram', 'username': '@renamed'}, accounts[2]])
        exported = self.request('GET', '/api/export/catalog')[1]['models'][0]
        self.assertEqual(exported['social_accounts'], edited['model']['social_accounts'])
        self.request('PATCH', f"/api/models/{model['id']}", {'social_accounts': []})
        self.assertEqual(self.request('GET', f"/api/models/{model['id']}")[1]['model']['social_accounts'], [])

    def test_social_account_validation_is_atomic(self):
        self.login()
        model = self.create_model()
        self.assertEqual(model['social_accounts'], [])
        invalid = [None, 'instagram:example', [{}], [{'platform': 'Instagram'}],
                   [{'platform': '', 'username': 'example'}],
                   [{'platform': 'X'*81, 'username': 'example'}],
                   [{'platform': 'Instagram', 'username': 'x'*201}],
                   [{'platform': 'Instagram', 'username': 'bad\nusername'}],
                   [{'platform': 'Instagram', 'username': 'example', 'token': 'unsupported'}],
                   [{'platform': 'Instagram', 'username': 'example'}]*101]
        for accounts in invalid:
            status, _, _ = self.request('PATCH', f"/api/models/{model['id']}",
                                        {'name': 'Do not save', 'social_accounts': accounts})
            self.assertEqual(status, 400, accounts)
        current = self.request('GET', f"/api/models/{model['id']}")[1]['model']
        self.assertEqual(current['name'], model['name'])
        self.assertEqual(current['social_accounts'], [])

    def test_model_creation_retry_is_idempotent_even_after_restart_and_deletion(self):
        self.login()
        payload = {'name': 'Created once', 'creation_token': 'stable-model-request-token-123456'}
        first_status, first, _ = self.request('POST', '/api/models', payload)
        status, replay, _ = self.request('POST', '/api/models', {**payload, 'name': 'Unsaved form change'})
        self.assertEqual((first_status, status), (201, 200))
        self.assertEqual(first['model']['id'], replay['model']['id'])
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['model']['name'], 'Created once')
        self.assertEqual(len(self.request('GET', '/api/models')[1]['models']), 1)
        from imagedetector.db import Store
        reopened = Store(self.store.root)
        with reopened.connection() as db:
            self.assertEqual(db.execute('SELECT model_id FROM model_create_requests WHERE token=?',
                                        (payload['creation_token'],)).fetchone()[0], first['model']['id'])
        self.request('DELETE', f"/api/models/{first['model']['id']}")
        self.assertEqual(self.request('POST', '/api/models', payload)[0], 409)
        self.assertEqual(self.request('GET', '/api/models')[1]['models'], [])

    def test_replacement_with_reused_model_id_cannot_receive_an_inflight_upload(self):
        from imagedetector import media
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        original_ingest = media.ingest_bytes
        original_request = self.app.reference_uploads.request
        for stage, color in (('before_ingest', 'red'), ('after_ingest', 'blue'), ('before_intent', 'green')):
            with self.subTest(stage=stage):
                model = self.create_model(name='Original upload target')
                def replace_model():
                    with self.store.connection() as db:
                        db.execute('DELETE FROM models WHERE id=?', (model['id'],))
                        db.execute('INSERT INTO models(id,name,consent,created_at,updated_at) VALUES(?,?,1,?,?)',
                                   (model['id'], 'Different replacement model', model['created_at'] + 1, time.time()))
                def ingest(*args, **kwargs):
                    if stage == 'before_ingest':
                        replace_model()
                    result = original_ingest(*args, **kwargs)
                    if stage == 'after_ingest':
                        replace_model()
                    return result
                def request_intent(*args, **kwargs):
                    if stage == 'before_intent':
                        replace_model()
                    return original_request(*args, **kwargs)
                with mock.patch.object(media, 'ingest_bytes', side_effect=ingest), mock.patch.object(self.app.reference_uploads, 'request', side_effect=request_intent):
                    status, response, _ = self.request('POST', f"/api/models/{model['id']}/photos", raw=test_api.image_bytes(color))
                self.assertIn(status, (400, 409), response)
                with self.store.connection() as db:
                    for table in ('model_images', 'face_refs', 'reference_uploads'):
                        self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table} WHERE model_id=?', (model['id'],)).fetchone()[0], 0, table)
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM images WHERE model_id=?', (model['id'],)).fetchone()[0], 0)

    def test_single_face_upload_is_assigned_named_and_enrolled_without_prior_reference(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model(name='New model')
        uploaded = self.upload(model['id'])
        self.assertEqual(uploaded['assignment'], 'assigned')
        self.assertIsNotNone(uploaded['reference_upload'])
        details = self.request('GET', f"/api/models/{model['id']}")[1]['model']
        self.assertEqual((details['reference_count'], details['collection_count']), (1, 1))
        image = self.request('GET', f"/api/images/{uploaded['image_id']}")[1]['image']
        self.assertEqual(image['model_id'], model['id'])
        self.assertEqual(image['faces'][0]['label'], 'New model')
        self.assertIn('model:new-model', image['auto_tags'])
        status, work, _ = self.request('GET', f"/api/models/{model['id']}/reference-uploads")
        self.assertEqual(status, 200, work)
        self.assertEqual((work['uploads'][0]['status'], work['pending_count']), ('enrolled', 0))
        self.assertNotIn('embedding', json.dumps(work))
        duplicate = self.upload(model['id'])
        self.assertEqual(duplicate['status'], 'duplicate')
        self.assertEqual(duplicate['image_id'], uploaded['image_id'])
        self.assertEqual(self.request('GET', f"/api/models/{model['id']}")[1]['model']['reference_count'], 1)

    def test_multiface_upload_waits_for_exact_selection(self):
        self.login()
        class GroupAnalyzer(DeterministicAnalyzer):
            def _detect_faces(self, pixels, engine):
                first = super()._detect_faces(pixels, engine)[0]
                return [first, {**first, 'bbox': [80, 20, 50, 70]}]
        self.app.analyzer = GroupAnalyzer(self.store)
        model = self.create_model()
        uploaded = self.upload(model['id'])
        work = self.request('GET', f"/api/models/{model['id']}/reference-uploads")[1]['uploads'][0]
        self.assertEqual(work['status'], 'needs_selection')
        self.assertEqual(self.request('GET', f"/api/models/{model['id']}")[1]['model']['reference_count'], 0)
        route = f"/api/models/{model['id']}/reference-uploads/{work['id']}/select"
        status, _, _ = self.request('POST', route, {'face_index': 1, 'face_key': 'wrong'})
        self.assertEqual(status, 400)
        status, selected, _ = self.request('POST', route, {'face_index': 1, 'face_key': work['faces'][1]['face_key']})
        self.assertEqual(status, 202, selected)
        self.wait_analysis()
        refs = self.request('GET', f"/api/models/{model['id']}/references")[1]['references']
        self.assertEqual([(row['image_id'], row['face_index']) for row in refs], [(uploaded['image_id'], 1)])

    def test_unavailable_engine_keeps_photo_and_supports_retry(self):
        self.login()
        self.app.analyzer._runtime_checked = True
        self.app.analyzer._runtime_error = 'Fixture missing runtime'
        model = self.create_model()
        uploaded = self.upload(model['id'])
        work = self.request('GET', f"/api/models/{model['id']}/reference-uploads")[1]['uploads'][0]
        self.assertEqual(work['status'], 'unavailable')
        self.assertEqual(self.request('GET', f"/api/images/{uploaded['image_id']}")[0], 200)
        self.app.analyzer = DeterministicAnalyzer(self.store)
        status, data, _ = self.request('POST', f"/api/models/{model['id']}/reference-uploads/{work['id']}/retry", {})
        self.assertEqual(status, 202, data)
        self.wait_analysis()
        work = self.request('GET', f"/api/models/{model['id']}/reference-uploads")[1]['uploads'][0]
        self.assertEqual(work['status'], 'enrolled')

    def test_options_consent_csrf_corrupt_and_model_scope(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model(consent=False)
        route=f"/api/models/{model['id']}/photos"
        self.assertEqual(self.request('POST', route, raw=test_api.image_bytes('red'))[0], 400)
        self.assertEqual(self.request('GET', '/api/images')[1]['total'], 0)
        self.assertEqual(self.request('POST', route+'?enroll=0', raw=test_api.image_bytes('red'), csrf=False)[0], 403)
        self.assertEqual(self.request('POST', route+'?assign=invalid&enroll=0', raw=test_api.image_bytes('red'))[0], 400)
        self.assertEqual(self.request('POST', route+'?enroll=0', raw=b'corrupt image data')[0], 400)
        saved = self.upload(model['id'], options='assign=0&enroll=0')
        self.assertEqual(saved['assignment'], 'collection_only')
        self.assertIsNone(saved['reference_upload'])
        image = self.request('GET', f"/api/images/{saved['image_id']}")[1]['image']
        self.assertIsNone(image['model_id'])
        self.assertEqual(image['collections'][0]['id'], model['id'])
        other = self.create_model(name='Another')
        pending = self.upload(other['id'], 'blue')['reference_upload']
        self.assertEqual(self.request('POST', f"/api/models/{model['id']}/reference-uploads/{pending['id']}/retry", {})[0], 400)

    def test_duplicate_does_not_replace_another_models_assignment_or_reference(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        first, second = self.create_model(name='First'), self.create_model(name='Second')
        original = self.upload(first['id'])
        duplicate = self.upload(second['id'])
        self.assertEqual(duplicate['image_id'], original['image_id'])
        self.assertEqual(duplicate['assignment'], 'kept_existing')
        image = self.request('GET', f"/api/images/{original['image_id']}")[1]['image']
        self.assertEqual(image['model_id'], first['id'])
        self.assertEqual({row['id'] for row in image['collections']}, {first['id'], second['id']})
        work = self.request('GET', f"/api/models/{second['id']}/reference-uploads")[1]['uploads'][0]
        self.assertEqual(work['status'], 'error')
        self.assertEqual(self.request('GET', f"/api/models/{second['id']}")[1]['model']['reference_count'], 0)

    def test_new_uploaded_reference_scans_existing_collection_into_review_queue(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model()
        status, collected, _ = self.request('POST', f"/api/import?model_id={model['id']}", raw=test_api.image_bytes('blue'))
        self.assertEqual(status, 201, collected)
        self.wait_analysis()
        self.assertEqual(self.request('GET', f"/api/enrollment?model_id={model['id']}")[1]['total'], 0)
        uploaded = self.upload(model['id'])
        queue = self.request('GET', f"/api/enrollment?model_id={model['id']}")[1]
        self.assertEqual(queue['total'], 1, queue)
        self.assertEqual(queue['candidates'][0]['image_id'], collected['image_id'])
        self.assertNotEqual(queue['candidates'][0]['image_id'], uploaded['image_id'])
        self.assertEqual(self.request('GET', f"/api/models/{model['id']}")[1]['model']['reference_count'], 1)

    def test_startup_recovers_upload_even_when_previous_image_analysis_finished(self):
        from imagedetector.media import ingest_bytes
        from imagedetector.server import Application
        self.login()
        model = self.create_model()
        image_id = ingest_bytes(self.store, test_api.image_bytes('red'), model_id=model['id'],
                                config={'min_width': 0, 'min_height': 0})['image_id']
        intent = self.app.reference_uploads.request(model['id'], image_id)
        with self.store.connection() as db:
            db.execute("UPDATE images SET analysis_status='done' WHERE id=?", (image_id,))
            db.execute("UPDATE reference_uploads SET status='processing' WHERE id=?", (intent['id'],))
            old_token = db.execute('SELECT request_token FROM reference_uploads WHERE id=?', (intent['id'],)).fetchone()[0]
        self.app.close()
        self.app = Application(self.store, start_workers=False, analyzer=DeterministicAnalyzer(self.store))
        self.server.app = self.app
        self.cookie = self.csrf = ''
        self.login()
        with self.store.connection() as db:
            image = db.execute('SELECT analysis_status FROM images WHERE id=?', (image_id,)).fetchone()
            recovered = db.execute('SELECT status,request_token FROM reference_uploads WHERE id=?', (intent['id'],)).fetchone()
        self.assertEqual(image['analysis_status'], 'queued')
        self.assertEqual(recovered['status'], 'pending')
        self.assertNotEqual(recovered['request_token'], old_token)
        self.app.queue_analysis(image_id)
        self.wait_analysis()
        self.assertEqual(self.request('GET', f"/api/models/{model['id']}/reference-uploads")[1]['uploads'][0]['status'], 'enrolled')

    @unittest.skipUnless(os.environ.get('IMAGEDETECTOR_TEST_MODEL_DIR') and os.environ.get('IMAGEDETECTOR_TEST_FIXTURES'),
                         'Optional real-inference fixtures/models have not been configured')
    def test_real_inference_enrolls_uploaded_reference_through_http(self):
        from imagedetector.recognition import DEFAULT_FILES
        self.login()
        for key, filename in DEFAULT_FILES.items():
            self.store.set_setting(key, str(Path(os.environ['IMAGEDETECTOR_TEST_MODEL_DIR']) / filename))
        model = self.create_model(name='Uploaded reference model')
        raw = (Path(os.environ['IMAGEDETECTOR_TEST_FIXTURES']) / 'face.jpg').read_bytes()
        status, saved, _ = self.request('POST', f"/api/models/{model['id']}/photos", raw=raw,
                                        headers={'Content-Type': 'image/jpeg', 'X-Filename': 'reference.jpg'})
        self.assertEqual(status, 201, saved)
        self.wait_analysis()
        upload = self.request('GET', f"/api/models/{model['id']}/reference-uploads")[1]['uploads'][0]
        self.assertEqual(upload['status'], 'enrolled', upload)
        self.assertEqual(upload['model_name'], 'Uploaded reference model')
        self.assertEqual(self.request('GET', f"/api/models/{model['id']}")[1]['model']['reference_count'], 1)
        face = self.request('GET', f"/api/images/{saved['image_id']}")[1]['image']['faces'][upload['face_index']]
        self.assertEqual(face['label'], 'Uploaded reference model')


if __name__ == '__main__':
    unittest.main()
