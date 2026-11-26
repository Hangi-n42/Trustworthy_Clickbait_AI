"""Read-only corpus audit. Prefer ZIPs; use extracted folders when ZIPs are absent."""
import argparse
from collections import Counter, defaultdict
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile


def digest(text):
    return hashlib.sha256(re.sub(r"\s+", " ", text).strip().encode()).hexdigest()


def pair_digest(title, body):
    # Fixed-length component hashes preserve the title/body boundary.
    return digest(digest(title) + digest(body))


def effective_input(obj):
    source, label = obj["sourceDataInfo"], obj["labeledDataInfo"]
    if source["partNum"] == "P1":
        return label["newTitle"], source["newsContent"]
    sentences = sorted(label["processSentenceInfo"], key=lambda x: int(x["sentenceNo"]))
    return source["newsTitle"], "\n".join(s["sentenceContent"] for s in sentences)


def summary(values):
    values = sorted(values)
    if not values:
        return {}
    return {"n": len(values), "min": values[0], "median": values[len(values)//2],
            "p95": values[int((len(values)-1)*.95)], "max": values[-1]}


def profile_aihub(root):
    result = {"root": str(root), "counting_unit": "one labeled JSON; prefer ZIP over extracted copy with the same stem",
              "archives": [], "splits": {}, "errors": [], "training_samples": []}
    ids, bodies, pairs = {}, {}, {}
    pair_labels = defaultdict(set)
    scoped_bodies, scoped_pairs = defaultdict(Counter), defaultdict(Counter)
    result['P2_unchanged_positive_records'] = []
    for split in ("Training", "Validation"):
        parent = root / "01-1.정식개방데이터" / split / "02.라벨링데이터"
        archives = sorted(parent.glob("*.zip"))
        zipped_stems = {p.stem for p in archives}
        archives += sorted(p for p in parent.iterdir() if p.is_dir() and p.name not in zipped_stems)
        totals, categories, parts, labels, patterns, quality = [Counter() for _ in range(6)]
        split_ids, split_bodies, split_pairs = Counter(), Counter(), Counter()
        lengths = defaultdict(list)
        for path in archives:
            st = path.stat()
            archive = {"path": str(path.relative_to(root)), "storage": "directory" if path.is_dir() else "ZIP",
                       "mtime_ns": st.st_mtime_ns}
            if path.is_file():
                archive.update({"bytes": st.st_size, "sha256": hashlib.file_digest(path.open("rb"), "sha256").hexdigest()})
            counts = Counter()
            with (nullcontext() if path.is_dir() else ZipFile(path)) as z:
                members = sorted(n for n in z.namelist() if n.endswith(".json")) if z else sorted(str(p.relative_to(path)) for p in path.rglob("*.json"))
                for member in members:
                    try:
                        obj = json.loads(z.read(member) if z else (path / member).read_bytes())
                        source, label = obj["sourceDataInfo"], obj["labeledDataInfo"]
                        title, body = effective_input(obj)
                        part, cls = source["partNum"], label["clickbaitClass"]
                        counts[str(cls)] += 1
                        totals["records"] += 1
                        categories[source["newsCategory"]] += 1
                        parts[part] += 1
                        labels[str(cls)] += 1
                        patterns[str(source["processPattern"])] += 1
                        totals[part + "_class_" + str(cls)] += 1
                        totals[part + "_process_" + source["processType"]] += 1
                        split_ids[source["newsID"]] += 1
                        split_bodies[digest(source["newsContent"])] += 1
                        scoped_bodies[(split,part)][digest(source['newsContent'])] += 1
                        ph = pair_digest(title, body)
                        split_pairs[ph] += 1
                        scoped_pairs[(split,part)][ph] += 1
                        pair_labels[ph].add(cls)
                        lengths[part + "_title_chars"].append(len(title))
                        lengths[part + "_body_chars"].append(len(body))
                        for key, text in (("title", title), ("body", body)):
                            if not text.strip() or text.strip().lower() == "null": quality["empty_" + key] += 1
                        quality["invalid_label"] += cls not in (0, 1)
                        quality["label_useType_mismatch"] += cls != source.get("useType")
                        quality["label_directory_mismatch"] += cls != (1 if "NonClickbait" in path.name else 0)
                        quality["source_sentence_count_mismatch"] += len(source["sentenceInfo"]) != int(source["sentenceCount"])
                        if part == "P1":
                            quality["P1_newTitle_equals_original_class_" + str(cls)] += title == source["newsTitle"]
                            refs = label.get("referSentenceInfo", [])
                            quality["P1_any_reference_Y_class_" + str(cls)] += any(s.get("referSentenceyn") == "Y" for s in refs)
                        else:
                            processed = label["processSentenceInfo"]
                            seq = [s["sentenceNo"] for s in processed]
                            quality["P2_duplicate_sentenceNo"] += len(seq) != len(set(seq))
                            quality["P2_any_inconsistent_sentence_class_" + str(cls)] += any(s.get("subjectConsistencyYn") == "N" for s in processed)
                            old = "\n".join(s["sentenceContent"] for s in sorted(source["sentenceInfo"],key=lambda s:int(s["sentenceNo"])))
                            quality["P2_processed_equals_original_class_" + str(cls)] += digest(body) == digest(old)
                            if cls == 0 and digest(body) == digest(old):
                                result['P2_unchanged_positive_records'].append({'split':split,'archive':path.name,'member':member,'newsID':source['newsID']})
                        if split == "Training" and member == members[0]:
                            result["training_samples"].append({"archive": path.name, "member": member,
                                "part": part, "class": cls, "source_keys": list(source), "label_keys": list(label),
                                "original_title": source["newsTitle"], "effective_title": title,
                                "original_body_chars": len(source["newsContent"]), "effective_body_chars": len(body)})
                    except Exception as exc:
                        result["errors"].append({"archive": path.name, "member": member, "error": str(exc)})
                archive.update({"members": len(members), "classes": dict(counts)})
                source_parent = root / "01-1.정식개방데이터" / split / "01.원천데이터"
                source_stem = path.stem.replace("TL_", "TS_", 1).replace("VL_", "VS_", 1)
                source_zip, source_dir = source_parent / (source_stem + ".zip"), source_parent / source_stem
                if source_zip.exists():
                    with ZipFile(source_zip) as sz:
                        source_names = {Path(n).stem for n in sz.namelist() if n.endswith(".json")}
                    archive["source_inventory_method"] = "ZIP names only"
                elif source_dir.exists():
                    source_names = {p.stem for p in source_dir.glob("*.json")}
                    archive["source_inventory_method"] = "extracted filenames only"
                else:
                    source_names = set()
                    archive["source_inventory_method"] = "missing"
                label_names = {Path(n).stem.removesuffix("_L") for n in members}
                archive["source_missing_ids"] = len(label_names - source_names)
                archive["source_extra_ids"] = len(source_names - label_names)
            archive["changed_during_read"] = (path.stat().st_mtime_ns != st.st_mtime_ns or path.stat().st_size != st.st_size) if path.exists() else True
            archive["change_check_scope"] = "container stat only; nested file modifications are not excluded"
            result["archives"].append(archive)
            print(split, path.name, len(members), flush=True)
        ids[split], bodies[split], pairs[split] = split_ids, split_bodies, split_pairs
        result["splits"][split] = {"archive_count":len(archives), "totals":dict(totals), "categories":dict(categories),
            "parts":dict(parts), "labels":dict(labels), "patterns":dict(patterns), "quality":dict(quality),
            "lengths":{k:summary(v) for k,v in lengths.items()},
            "unique_ids":len(split_ids), "duplicate_id_extra_records":sum(split_ids.values())-len(split_ids),
            "unique_original_bodies_normalized":len(split_bodies), "unique_effective_pairs_normalized":len(split_pairs)}
    result["cross_split"] = {}
    for name, mapping in (("newsID",ids),("original_body_normalized",bodies),("effective_pair_normalized",pairs)):
        overlap = mapping["Training"].keys() & mapping["Validation"].keys()
        result["cross_split"][name] = {"shared_distinct_values":len(overlap),
            "training_records_with_shared_value":sum(mapping["Training"][k] for k in overlap),
            "validation_records_with_shared_value":sum(mapping["Validation"][k] for k in overlap)}
    result["effective_pair_conflicting_label_groups"] = sum(len(v)>1 for v in pair_labels.values())
    result['cross_split_by_part'] = []
    for name,mapping in (('original_body_normalized',scoped_bodies),('effective_pair_normalized',scoped_pairs)):
        for train_part in ('P1','P2'):
            for validation_part in ('P1','P2'):
                left,right=mapping[('Training',train_part)],mapping[('Validation',validation_part)]
                overlap=left.keys() & right.keys()
                result['cross_split_by_part'].append({'field':name,'training_part':train_part,'validation_part':validation_part,
                    'shared_distinct_values':len(overlap),'training_records':sum(left[k] for k in overlap),'validation_records':sum(right[k] for k in overlap)})
    return result


def profile_webis(root):
    path = root / "clickbait17-train-170630.zip"
    result = {"archive":str(path), "archive_present_at_audit":path.exists()}
    if path.exists():
        result.update({"bytes":path.stat().st_size,
            "sha256":hashlib.file_digest(path.open("rb"),"sha256").hexdigest(),
            "md5":hashlib.file_digest(path.open("rb"),"md5").hexdigest()})
    with (ZipFile(path) if path.exists() else nullcontext()) as z:
        if z is not None:
            result["member_extensions"] = dict(Counter(Path(n).suffix for n in z.namelist() if not n.endswith("/")))
            json_names = [n for n in z.namelist() if n.endswith(".jsonl")]
        else:
            json_names = ['clickbait17-validation-170630/'+n+'.jsonl' for n in ('instances','truth')]
            result['storage_note'] = 'ZIP absent; profile extracted JSONL only. Archive identity requires earlier evidence or an official checksum.'
        result["json_files"] = []
        data = {}
        for name in json_names:
            raw = z.read(name) if z is not None else (root / name).read_bytes()
            data[Path(name).stem] = [json.loads(line) for line in raw.splitlines() if line.strip()]
            extracted = root / name
            result["json_files"].append({"member":name, "records":len(data[Path(name).stem]),
                "sha256":hashlib.sha256(raw).hexdigest(), "extracted_exists":extracted.exists(),
                "extracted_identical":(extracted.exists() and hashlib.file_digest(extracted.open('rb'),'sha256').hexdigest()==hashlib.sha256(raw).hexdigest()) if z is not None else None})
        instances, truth = data["instances"], data["truth"]
        ti, ii = Counter(x["id"] for x in truth), Counter(x["id"] for x in instances)
        result.update({"instance_keys":list(instances[0]), "truth_keys":list(truth[0]),
            "labels":dict(Counter(x["truthClass"] for x in truth)),
            "missing_truth_ids":len(ii.keys()-ti.keys()), "missing_instance_ids":len(ti.keys()-ii.keys()),
            "duplicate_instance_ids":len(instances)-len(ii), "duplicate_truth_ids":len(truth)-len(ti),
            "empty_postText":sum(not ''.join(x['postText']).strip() for x in instances),
            "empty_targetParagraphs":sum(not ''.join(x['targetParagraphs']).strip() for x in instances),
            "empty_targetTitle":sum(not x['targetTitle'].strip() for x in instances),
            "post_equals_target_title":sum(' '.join(x['postText']).strip()==x['targetTitle'].strip() for x in instances),
            "post_chars":summary([len(' '.join(x['postText'])) for x in instances]),
            "body_chars":summary([len('\n'.join(x['targetParagraphs'])) for x in instances]),
            "unique_posts_normalized":len({digest(' '.join(x['postText'])) for x in instances}),
            "unique_bodies_normalized":len({digest('\n'.join(x['targetParagraphs'])) for x in instances}),
            "annotator_count":dict(Counter(len(x['truthJudgments']) for x in truth)),
            "judgment_values":dict(Counter(str(v) for x in truth for v in x['truthJudgments'])),
            "mixed_judgments":sum(len(set(x['truthJudgments']))>1 for x in truth),
            "truthMean_average":sum(x['truthMean'] for x in truth)/len(truth),
            "truthMean_range":[min(x['truthMean'] for x in truth),max(x['truthMean'] for x in truth)]})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('--aihub',type=Path,required=True)
    parser.add_argument('--webis',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    # Small input reconstruction check: P1 must use the new title; P2 the processed sentences.
    assert effective_input({'sourceDataInfo':{'partNum':'P1','newsContent':'body'},'labeledDataInfo':{'newTitle':'new'}})==('new','body')
    assert effective_input({'sourceDataInfo':{'partNum':'P2','newsTitle':'t'},'labeledDataInfo':{'processSentenceInfo':[{'sentenceNo':2,'sentenceContent':'b'},{'sentenceNo':1,'sentenceContent':'a'}]}})==('t','a\nb')
    assert pair_digest('a b','c') != pair_digest('a','b c')
    report = {"started_at_utc":datetime.now(timezone.utc).isoformat(),
              "method":"Full JSON parse of labeled AI-Hub ZIPs or extracted folders and Webis text files; whitespace-normalized exact hashes; title/body pair uses separate fixed-length hashes; no model inference, no semantic relabeling, no media decoding."}
    report['webis'] = profile_webis(args.webis)
    report['aihub'] = profile_aihub(args.aihub)
    report['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print('SAVED',args.output,flush=True)
