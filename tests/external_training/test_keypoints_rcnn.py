"""Run in the pinned external training environment, separate from Desktop CI."""
from pathlib import Path
import sys

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'desktop'))
from test_cv2d_keypoints import revision_fixture, revision_content, kp_policy, claim
from backend.studio.cv2d_keypoint_policy import build_keypoint_evidence_set
from backend.studio.cv2d_keypoint_coco_candidate import project_keypoints_candidate
from backend.studio.training_class_mapping import canonical, digest
from scripts.qualify_keypoints_rcnn import smoke


def test_keypointrcnn_candidate_and_digest_guard(tmp_path):
    descriptor, taxonomy, revision = revision_fixture()
    Image.new('RGB', (7, 3), 'gray').save(tmp_path / 'image.png')
    policy = kp_policy(descriptor, taxonomy)
    raw, _ = build_keypoint_evidence_set(descriptor, taxonomy, revision, [claim(policy)],
                                         revision_content(descriptor, taxonomy, revision, policy))
    projection = project_keypoints_candidate(raw, digest(raw), descriptor, taxonomy, revision,
        {digest(policy): policy}, digest(policy), image_id=1, file_name='image.png',
        category_ids={'PL-DAMAGE': 1}, annotation_ids={'object-1': 1})
    data = canonical(projection['coco'])
    path = tmp_path / 'instances.json'
    path.write_bytes(data)
    with pytest.raises(ValueError, match='digest mismatch'):
        smoke(path, tmp_path, '0' * 64)
    result = smoke(path, tmp_path, digest(data))
    assert result['optimizerUpdated'] and not result['trainingEligible']
    assert result['predictionShape'][1:] == [3, 3]
    assert result['losses']['loss_keypoint'] > 0
