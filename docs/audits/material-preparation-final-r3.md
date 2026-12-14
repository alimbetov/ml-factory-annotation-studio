# R3 — strict standardization gate

Scope: DesktopStudio, strict CropMaster preview, direct original image/frame, no schema change.
Policy SARA_DIRECT_SOURCE_CROP_1_TO_1_V1: an explicit in-bounds crop, original pixel
resolution, fixed W/H, no preprocessing rotation, scaling, padding or enhancement.
This deliberately rejects even geometrically valid pre-rotation: SARA v1 requires
one direct 1:1 preparation edge. Natural black pixels are valid. Custom dimensions
remain available; selecting a named profile requires exact dimensions in preview.
Tiling cannot silently create smaller tiles in strict mode. Historical Studio
fixtures remain compatible; new Desktop annotation revisions and legacy dataset
export reject unsafe prepared bases. No historical rows are deleted.

Open: server-authoritative project dimensions, domain thresholds and policy
(R5), semantic inheritance classification (R4), project submission acceptance
including historical materials and SARA exchange (R6), live/physical UAT (R7).
CI must qualify this exact SHA; implementation is not acceptance.
