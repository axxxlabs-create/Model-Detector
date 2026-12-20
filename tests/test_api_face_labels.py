"""Face display names derive from model IDs without rewriting detections."""

import json
import unittest

import test_api
from test_recognition import DeterministicAnalyzer


class FaceLabelAPITests(unittest.TestCase):
    setUp = test_api.HTTPTests.setUp
    tearDown = test_api.HTTPTests.tearDown
    request = test_api.HTTPTests.request
    login = test_api.HTTPTests.login
    create_model = test_api.HTTPTests.create_model
    import_image = test_api.HTTPTests.import_image

    def reference(self, name="Zoë & Alex <Studio>"):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model(name=name)
        image_id = self.import_image()
        status, result, _ = self.request("POST", f"/api/images/{image_id}/enroll", {"model_id": model['id']})
        self.assertEqual(status, 200, result)
        return model, image_id

    def test_reference_names_follow_model_rename_and_delete_without_rewriting_faces(self):
        model, image_id = self.reference()
        face = self.request("GET", f"/api/images/{image_id}")[1]['image']['faces'][0]
        self.assertEqual((face['label'], face['model_name'], face['model_id'], face['identity_status']),
                         (model['name'], model['name'], model['id'], 'enrolled'))
        with self.store.connection() as db:
            original = db.execute("SELECT faces FROM images WHERE id=?", (image_id,)).fetchone()[0]
            self.assertNotIn('model_name', original)
            self.assertNotIn('label', original)
        changed = 'Renamed 模特'
        self.request('PATCH', f"/api/models/{model['id']}", {'name': changed})
        self.assertEqual(self.request('GET', f'/api/images/{image_id}')[1]['image']['faces'][0]['label'], changed)
        self.assertEqual(self.request('GET', '/api/images')[1]['images'][0]['faces'][0]['label'], changed)
        reference = self.request('GET', f"/api/models/{model['id']}/references")[1]['references'][0]
        self.assertEqual((reference['model_id'], reference['model_name'], reference['label']), (model['id'], changed, changed))
        self.assertNotIn('embedding', json.dumps(reference))
        with self.store.connection() as db:
            self.assertEqual(db.execute('SELECT faces FROM images WHERE id=?', (image_id,)).fetchone()[0], original)
        self.request('DELETE', f"/api/models/{model['id']}")
        face = self.request('GET', f'/api/images/{image_id}')[1]['image']['faces'][0]
        self.assertEqual((face['label'], face['identity_status'], face['model_id']), ('Unknown face', 'unknown', None))

    def test_pending_labels_use_model_name_and_change_after_bulk_confirmation(self):
        model, reference_id = self.reference('Original model')
        candidate_id = self.import_image('blue')
        with self.store.connection() as db:
            db.execute('INSERT INTO model_images(model_id,image_id,created_at) VALUES(?,?,1)', (model['id'], candidate_id))
        self.app.analyzer.match(candidate_id)
        face = self.request('GET', f'/api/images/{candidate_id}')[1]['image']['faces'][0]
        self.assertEqual((face['label'], face['identity_status']), ('Original model (pending)', 'pending'))
        self.request('PATCH', f"/api/models/{model['id']}", {'name': 'Current name'})
        queue = self.request('GET', '/api/enrollment')[1]['candidates'][0]
        self.assertEqual((queue['model_name'], queue['label']), ('Current name', 'Current name (pending)'))
        face = self.request('GET', f'/api/images/{candidate_id}')[1]['image']['faces'][0]
        self.assertEqual(face['label'], 'Current name (pending)')
        self.request('POST', '/api/enrollment/review', {'ids': [queue['id']], 'action': 'confirm'})
        face = self.request('GET', f'/api/images/{candidate_id}')[1]['image']['faces'][0]
        self.assertEqual((face['label'], face['identity_status']), ('Current name', 'enrolled'))
        self.assertEqual(self.request('GET', '/api/enrollment?status=confirmed')[1]['candidates'][0]['label'], 'Current name')

    def test_group_photo_uses_face_level_ids_and_does_not_inherit_collection_name(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        models = [self.create_model(name=name) for name in ('Alice', 'Bob', 'Collection only')]
        image_id = self.import_image()
        faces = self.app.analyzer._detect_faces(image_id, None)
        faces += [{**faces[0], 'bbox': [70, 20, 50, 70]}, {**faces[0], 'bbox': [130, 20, 50, 70]}]
        with self.store.connection() as db:
            db.execute('UPDATE images SET faces=?,model_id=? WHERE id=?', (json.dumps(faces), models[2]['id'], image_id))
            db.execute('INSERT INTO face_refs(model_id,image_id,face_index,embedding,created_at) VALUES(?,?,0,?,1)', (models[0]['id'], image_id, '[1,0,0]'))
            db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,1,?,.9,'confirmed')", (image_id, models[1]['id']))
            for index in (-1, 99):
                db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,?,?,1,'confirmed')", (image_id, index, models[2]['id']))
        actual = self.request('GET', f'/api/images/{image_id}')[1]['image']['faces']
        self.assertEqual([face['label'] for face in actual], ['Alice', 'Bob', 'Unknown face'])
        self.assertEqual([face['face_index'] for face in actual], [0, 1, 2])
        self.assertEqual([face['bbox'] for face in actual], [face['bbox'] for face in faces])

    def test_same_name_model_ids_conflict_instead_of_silently_picking_one(self):
        first, image_id = self.reference('Same name')
        second = self.create_model(name='Same name')
        with self.store.connection() as db:
            db.execute('INSERT INTO face_refs(model_id,image_id,face_index,embedding,created_at) VALUES(?,?,0,?,1)', (second['id'], image_id, '[1,0,0]'))
        face = self.request('GET', f'/api/images/{image_id}')[1]['image']['faces'][0]
        self.assertEqual((face['label'], face['identity_status'], face['model_id']), ('Conflicting model labels', 'conflict', None))
        self.assertEqual({row['model_id'] for row in face['model_candidates']}, {first['id'], second['id']})

    def test_rejected_matches_and_stale_pending_crops_do_not_name_faces(self):
        model, reference_id = self.reference('Reference model')
        image_id = self.import_image('blue')
        with self.store.connection() as db:
            db.execute('INSERT INTO model_images(model_id,image_id,created_at) VALUES(?,?,1)', (model['id'], image_id))
        self.app.analyzer.match(image_id)
        with self.store.connection() as db:
            faces = json.loads(db.execute('SELECT faces FROM images WHERE id=?', (image_id,)).fetchone()[0])
            faces[0]['bbox'][0] += 5
            db.execute('UPDATE images SET faces=? WHERE id=?', (json.dumps(faces), image_id))
            db.execute("UPDATE face_matches SET status='rejected' WHERE image_id=?", (image_id,))
        face = self.request('GET', f'/api/images/{image_id}')[1]['image']['faces'][0]
        self.assertEqual((face['label'], face['identity_status']), ('Unknown face', 'unknown'))


if __name__ == '__main__':
    unittest.main()
