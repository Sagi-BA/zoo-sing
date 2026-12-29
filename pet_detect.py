"""Run the official XPose animal landmark detector in a short-lived GPU process."""
import sys, os, json
from pathlib import Path
from PIL import Image
import numpy as np
root=Path(__file__).resolve().parent
lp=Path(os.environ.get('LIVEPORTRAIT_HOME',root/'.model/LivePortrait')).resolve()
sys.path.insert(0,str(lp))
try:
    import MultiScaleDeformableAttention
except ModuleNotFoundError:
    # Use XPose's bundled PyTorch kernel on CUDA when the C++ extension is absent.
    import types
    def forward(value,shapes,offsets,locations,weights,step):
        from src.utils.dependencies.XPose.models.UniPose.ops.functions.ms_deform_attn_func import ms_deform_attn_core_pytorch
        return ms_deform_attn_core_pytorch(value,shapes.tolist(),locations,weights.float())
    sys.modules['MultiScaleDeformableAttention']=types.SimpleNamespace(ms_deform_attn_forward=forward)
from src.config.crop_config import CropConfig
from src.utils.animal_landmark_runner import XPoseRunner
cfg=CropConfig()
detector=XPoseRunner(cfg.xpose_config_file_path,cfg.xpose_ckpt_path,cfg.xpose_embedding_cache_path)
for file in sys.argv[1:]:
    image=Image.open(file).convert('RGB')
    try:
        from src.utils.dependencies.XPose.predefined_keypoints import animal_face
        boxes,k=detector.get_unipose_output(detector.load_image(image)[1],'face',animal_face['keypoints'],0,.45)
        marks=k[0].numpy().reshape(9,2)*image.size
        print(file,marks.round(1))
        Path(file+'.json').write_text(json.dumps(marks.tolist()))
    except IndexError:
        print('No detection',file)
        Path(file+'.json').write_text('[]')

