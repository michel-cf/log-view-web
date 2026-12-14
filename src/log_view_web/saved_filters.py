import json


BASE_OPERATORS = {
    "date_time": {"equals", "after", "before", "between"},
    "level": {"equals"},
    "message": {"equals", "contains", "wildcard", "regex"},
}
CUSTOM_OPERATORS = {"equals", "contains", "wildcard", "regex"}


def validate_tree(tree: object) -> str:
    """Validate storage shape; JavaScript validates search syntax before applying."""
    if not isinstance(tree, dict) or set(tree) != {"operator", "children"} or tree["operator"] != "OR":
        raise ValueError("Provide a filter tree with an OR root.")
    ids: set[str] = set()

    def children(nodes: object, depth: int) -> None:
        if not isinstance(nodes, list) or depth > 32:
            raise ValueError("Filter trees must have children arrays and at most 32 levels.")
        for node in nodes:
            if not isinstance(node, dict) or set(node) - {
                "id", "enabled", "field", "operator", "value", "end", "case_sensitive", "children",
            }:
                raise ValueError("Invalid filter node.")
            identifier = node.get("id")
            field = node.get("field")
            operator = node.get("operator")
            if (
                not isinstance(identifier, str) or not identifier or len(identifier) > 100
                or identifier in ids or len(ids) >= 1000
                or not isinstance(field, str) or not field or len(field) > 100
                or not isinstance(operator, str)
                or operator not in BASE_OPERATORS.get(field, CUSTOM_OPERATORS)
                or not isinstance(node.get("enabled"), bool)
                or ("case_sensitive" in node and not isinstance(node["case_sensitive"], bool))
                or not isinstance(node.get("value"), str) or len(node["value"]) > 10000
                or ("end" in node and not isinstance(node["end"], str))
                or (operator == "between" and "end" not in node)
            ):
                raise ValueError("Invalid filter fields, duplicate IDs, or tree exceeds 1,000 nodes.")
            ids.add(identifier)
            children(node.get("children"), depth + 1)

    children(tree["children"], 0)
    serialized = json.dumps(tree, ensure_ascii=True)
    if len(serialized) > 200_000:
        raise ValueError("Filter trees must be at most 200,000 serialized characters.")
    return serialized
