"""公共规格的逐条材料；只展开有原文的功能和约束，不展开私有材料。"""


def spec_clause_materials(spec):
    items = []
    for collection, key, prefix in (("features", "feature_id", "FEA-"),
                                     ("constraints", "constraint_id", "CON-")):
        for row in spec.get(collection, []):
            clause = row.get(key, "")
            text = row.get("description", "")
            if isinstance(clause, str) and clause.startswith(prefix) and isinstance(text, str) and text.strip():
                items.append({"source_ref": "material_catalog:SPEC-" + clause,
                              "category": "spec", "text": text,
                              "source_refs": ["design_spec:" + clause]})
    return items
