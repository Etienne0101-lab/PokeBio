"""Specialized engineering agent roles + Chief Architect assignment.

Roles are orchestrated personas over shared deterministic tools, not
independent LLMs making conflicting changes. The Chief assigns each
defect kind to exactly one specialist deterministically.
"""
from __future__ import annotations

AGENTS = [
    {"id": "chief_3d_architect", "title": "Chief 3D Architect",
     "responsibilities": "pipeline oversight, task assignment, defect "
     "prioritisation, conflict resolution, production standards",
     "tools": ["inspect_mesh", "calculate_quality_score",
               "compare_asset_versions"]},
    {"id": "creature_modeling", "title": "Creature Modeling Specialist",
     "responsibilities": "geometry, topology, proportions, anatomical "
     "reconstruction",
     "tools": ["inspect_mesh", "repair_mesh", "analyze_topology",
               "analyze_normals", "detect_intersections"]},
    {"id": "anatomical_rigging", "title": "Anatomical Rigging Engineer",
     "responsibilities": "skeletons, joints, IK, skinning, deformation",
     "tools": ["analyze_anatomy", "generate_skeleton",
               "map_anatomical_joints", "configure_joint_constraints",
               "analyze_skinning_weights", "repair_skinning_weights",
               "generate_ik_chains", "validate_deformation"]},
    {"id": "animation_director", "title": "Character Animation Director",
     "responsibilities": "locomotion, gestures, expressions, sequences",
     "tools": ["generate_idle_animation", "generate_locomotion",
               "generate_turning_animation", "generate_jump_animation",
               "generate_landing_animation", "generate_facial_expression",
               "generate_secondary_motion", "blend_animation_clips",
               "validate_animation_transitions"]},
    {"id": "materials_texturing", "title": "Materials and Texturing Artist",
     "responsibilities": "PBR materials, UVs, textures, surface detail",
     "tools": ["rebuild_uv_mapping", "generate_materials"]},
    {"id": "motion_physics", "title": "Motion Physics Engineer",
     "responsibilities": "balance, collision, articulation, secondary "
     "movement",
     "tools": ["generate_secondary_motion", "detect_foot_sliding",
               "render_joint_stress_test"]},
    {"id": "technical_optimization",
     "title": "Technical Optimization Engineer",
     "responsibilities": "polygon budgets, LOD, GPU performance, "
     "compression",
     "tools": ["optimize_geometry", "generate_lod",
               "validate_gltf_export"]},
    {"id": "quality_assurance", "title": "Quality Assurance Engineer",
     "responsibilities": "automated testing, visual inspection, defect "
     "detection",
     "tools": ["render_model_turntable", "render_animation_preview",
               "detect_mesh_deformation", "calculate_quality_score",
               "validate_gltf_export"]},
]

# defect kind -> (agent, blender operation, description)
ASSIGNMENTS = {
    "static_model": ("anatomical_rigging", "generate_skeleton",
                     "Generate anatomical skeleton for unrigged model "
                     "(candidate working copy)"),
    "no_animation_clips": ("animation_director", "generate_locomotion",
                           "Author locomotion/idle clips or verify "
                           "procedural coverage per movement profile"),
    "uncertain_audit": ("quality_assurance", "render_model_turntable",
                        "Visual inspection render set to resolve audit "
                        "uncertainty"),
    "multi_head_facial": ("animation_director",
                          "generate_facial_expression",
                          "Per-head facial control design (overlay "
                          "currently suppressed)"),
    "face_registration": ("animation_director",
                          "generate_facial_expression",
                          "Refine facial registration against painted "
                          "eye positions"),
    "orientation_correction": ("creature_modeling", "inspect_mesh",
                               "Verify native up/forward correction "
                               "visually; bake into candidate if proven"),
    "appendage_excess": ("creature_modeling", "analyze_topology",
                         "Inspect appendage mass above head; confirm "
                         "head-core bounds"),
    "movement_coverage_gap": ("anatomical_rigging",
                              "map_anatomical_joints",
                              "Map missing movement components to joints"),
    "grounding_offset": ("motion_physics", "detect_foot_sliding",
                         "Verify feet-on-ground offset across states"),
    "motion_quality_low": ("animation_director", "generate_locomotion",
                           "Diagnose low telemetry motion quality; tune "
                           "gait/secondary parameters as candidate"),
    "no_blendshapes": ("animation_director", "generate_facial_expression",
                       "Facial articulation via overlay/bones; assess "
                       "blendshape authoring on candidate"),
    "unmapped_bones": ("anatomical_rigging", "map_anatomical_joints",
                       "Map unmapped bones to anatomical components"),
}

SEVERITY_WEIGHT = {"low": 0.25, "medium": 0.5, "high": 0.75,
                   "critical": 1.0}


def assign(defect: dict) -> tuple[str, str, str, float]:
    agent, operation, description = ASSIGNMENTS[defect["kind"]]
    priority = SEVERITY_WEIGHT[defect["severity"]] * 100
    return agent, operation, description, priority
