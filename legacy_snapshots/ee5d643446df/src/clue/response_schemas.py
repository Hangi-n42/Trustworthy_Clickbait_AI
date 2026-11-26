"""JSON shapes for model decoding. Evidence and decisions are validated separately."""

TEXT = {"type": "string", "minLength": 1}


def choices(*values):
    return {"type": "string", "enum": list(values)}


def array(items):
    return {"type": "array", "items": items}


def object_schema(**properties):
    return {
        "type": "object", "properties": properties,
        "required": list(properties), "additionalProperties": False,
    }


def candidate_schema(paragraphs):
    # Bind each ID to its own verbatim paragraph during decoding, rather than
    # repairing a generated quote after the original response has been saved.
    citation = {"anyOf": [
        object_schema(segment_id=choices(key), quote=choices(text))
        for key, text in paragraphs.items()
    ]}
    score = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    fields = dict(
        scores=object_schema(IG=score, SE=score, HCI=score),
        assessment_status=None,
        clickbait_label=None,
        title_claim=TEXT,
        reason_codes=array(TEXT),
        reason=TEXT,
        citations=array(citation),
        conditions=array(TEXT),
        limitations={**array(TEXT), "minItems": 1},
    )
    assessable = {
        **fields,
        "assessment_status": choices("assessable"),
        "clickbait_label": choices("clickbait", "borderline", "non_clickbait"),
        "citations": {**fields["citations"], "minItems": 1},
    }
    insufficient = {
        **fields,
        "assessment_status": choices("insufficient_information"),
        "clickbait_label": choices("undetermined"),
    }
    return {"anyOf": [object_schema(**assessable), object_schema(**insufficient)]}


def headline_probe_schema(paragraph_ids):
    return object_schema(
        paragraph_id=choices("", *paragraph_ids), reason=TEXT,
        status=choices("supported", "borderline", "conflict", "unknown"),
    )


def field_probe_schema(conditions):
    return object_schema(
        title_status=choices("supported", "added", "unknown"),
        added_title_details=array(TEXT),
        condition_roles=object_schema(**{
            key: choices("constraint", "background", "unknown") for key in conditions
        }),
    )


def audit_schema(checks, source_locations):
    return object_schema(**{
        check: {"anyOf": [
            object_schema(
                status=choices(*statuses),
                locations={
                    **array(choices(*(("title",) if check == "title_claim" else source_locations))),
                    "minItems": minimum,
                },
                reason=TEXT,
            )
            for statuses, minimum in [(("match", "mismatch"), 1), (("unknown",), 0)]
        ]}
        for check in checks
    })


def background_schema(conditions):
    return object_schema(
        added_title_details=array(TEXT),
        background_condition_ids=array(choices(*conditions)),
        uncertain={"type": "boolean"},
    )


def citation_support_schema():
    return object_schema(reason=TEXT, status=choices("supported", "unsupported", "unknown"))
