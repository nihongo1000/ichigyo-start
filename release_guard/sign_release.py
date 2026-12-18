"""Run the official checks for a normal draft and sign its exact WordPress revision.

Execute on the reviewer-controlled runner. The reviewer and release private keys
must never be available to the writing or scheduling agent.
"""

import argparse
import base64
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

PROFILE = "ichigyo-normal-v1"
REVIEW_CHECKS = {
    "rival_pages_read_in_full",
    "facts_and_sources_verified",
    "independent_grade_response_verified",
    "independent_emphasis_response_verified",
    "all_images_visually_checked",
    "self_score_and_type_verified",
    "draft_readback_verified",
}
BUNDLE_FILES = {"plain.html", "facts.md", "research.log", "rival.log", "image-roles.json"}
AI_RESPONSE = re.compile(r"(?:採点|強調)-[0-9a-f]{64}\.response\.txt\Z")


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def digest(value):
    return hashlib.sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


def key_bytes(path):
    return base64.b64decode(path.read_bytes().strip(), validate=True)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        raise SystemExit(f"Unexpected HTTP redirect ({code}).")


def open_url(request):
    return build_opener(NoRedirect()).open(request, timeout=25)


def check_review(bundle, reviewer_key):
    raw = (bundle / "review.json").read_bytes()
    signature = base64.b64decode((bundle / "review.sig").read_bytes().strip(), validate=True)
    reviewer_key.verify(signature, raw)
    review = json.loads(raw)
    require(review.get("profile") == PROFILE and review.get("type") == "DEFAULT",
            "No trusted validator profile for this article type.")
    now = int(time.time())
    reviewed_at = review.get("reviewed_at")
    require(type(reviewed_at) is int and now - 86400 <= reviewed_at <= now,
            "The review timestamp is missing or expired.")
    require(review.get("checks") == dict.fromkeys(REVIEW_CHECKS, True),
            "The independent reviewer has not approved every required check.")
    require(type(review.get("self_score")) is int and 90 <= review["self_score"] <= 100,
            "Self-review must reach 90 points.")
    files = review.get("files", {})
    require(isinstance(files, dict) and BUNDLE_FILES <= files.keys(), "The reviewed bundle is incomplete.")
    responses = [name for name in files if AI_RESPONSE.fullmatch(name)]
    require(any(name.startswith("採点-") for name in responses) and
            any(name.startswith("強調-") for name in responses), "Independent responses are missing.")
    require(set(files) == BUNDLE_FILES | set(responses), "The review contains unsupported files.")
    inputs = {}
    for name, sha in files.items():
        data = (bundle / name).read_bytes()
        require(digest(data) == sha, f"Reviewed file changed: {name}")
        inputs[name] = data
    return review, inputs


def revision(post):
    return {
        "sha256": digest(post["content"]["raw"]),
        "title_sha256": digest(post["title"]["raw"]),
        "excerpt_sha256": digest(post["excerpt"]["raw"]),
        "slug": post["slug"],
        "categories": sorted(set(post["categories"])),
        "tags": sorted(set(post["tags"])),
        "featured": post["featured_media"],
    }


def wordpress_read(site, endpoint, query):
    from urllib.parse import urlencode

    credentials = base64.b64encode(
        (os.environ["WP_USER"] + ":" + os.environ["WP_APP_PASSWORD"]).encode()
    ).decode()
    url = site + "/wp-json/wp/v2/" + endpoint + "?" + urlencode(query)
    with open_url(Request(url, headers={"Authorization": "Basic " + credentials})) as response:
        require(urlsplit(response.url).netloc == urlsplit(site).netloc, "Unexpected WordPress server.")
        return json.load(response)


class ArticleImages(HTMLParser):
    def __init__(self, article):
        super().__init__()
        self.sources = {}
        self.feed(article)

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        attrs = dict(attrs)
        ids = re.findall(r"(?:^|\s)wp-image-([1-9][0-9]*)(?=\s|$)", attrs.get("class", ""))
        require(len(ids) == 1 and ids[0] not in self.sources and attrs.get("src"),
                "Article image is missing its unique WordPress media identity.")
        self.sources[ids[0]] = attrs["src"]


def check_media(site, approval, post, roles):
    expected = {str(post["featured_media"]), *roles.keys()}
    media = approval.get("media", {})
    require(post["featured_media"] > 0 and len(expected) == len(roles) + 1
            and set(media) == expected, "A reviewed image or its role is missing.")
    require("h2-photo" in roles.values() and "h3-diagram" in roles.values(),
            "A reviewed in-article photo and explanatory diagram are required.")
    images = ArticleImages(post["content"]["raw"]).sources
    require(set(images) == set(roles), "The article does not contain exactly the reviewed body images.")
    for identifier, sha in media.items():
        require(re.fullmatch(r"[1-9][0-9]*", identifier), "Invalid media ID.")
        obj = wordpress_read(site, f"media/{identifier}", {"_fields": "id,source_url"})
        source = obj["source_url"]
        parsed = urlsplit(source)
        require(identifier not in images or images[identifier] == source,
                "The article does not display the reviewed media source.")
        require(obj["id"] == int(identifier)
                and (parsed.scheme, parsed.netloc) == ("https", urlsplit(site).netloc),
                "The reviewed media is on an unexpected server.")
        with open_url(source) as response:
            require(urlsplit(response.url).netloc == parsed.netloc
                    and response.headers.get_content_type().startswith("image/"),
                    "The reviewed media did not resolve to an image.")
            require(digest(response.read(16 * 1024 * 1024 + 1)) == sha, "The reviewed image changed.")


def run_validators(args, review, inputs, post):
    with tempfile.TemporaryDirectory(prefix="ichigyo-release-") as tmp:
        directory = Path(tmp)
        ai = directory / "ai"
        ai.mkdir()
        for name, content in inputs.items():
            (ai if AI_RESPONSE.fullmatch(name) else directory).joinpath(name).write_bytes(content)
        rivals = inputs["rival.log"].decode("utf-8")
        counts = re.search(r"^RIVAL_READ OK pages=([3-7]) .*\bmap=ok\b", rivals, re.M)
        good = re.findall(r"^RIVAL_PAGE ok (?!off_target\b).*?(https://\S+)", rivals, re.M)
        require(counts is not None and len(set(good)) == int(counts[1]),
                "Required full-page research evidence is missing.")
        raw = post["content"]["raw"]
        title = post["title"]["raw"]
        require("-->" not in title, "Unexpected article title.")
        final_file = directory / "final.html"
        final_file.write_text(f"<!-- {title} -->\n{raw}", encoding="utf-8")
        marked_file = directory / "emphasized.html"
        env = dict(os.environ, ICHIGYO_AI="gpt", ICHIGYO_AI_DIR=str(ai), ICHIGYO_RIVAL_FULL="1",
                   ICHIGYO_STATE_DIR=str(args.state), PYTHONPATH=os.pathsep.join([str(args.kit), str(args.scripts)]))
        emphasis = subprocess.run(
            [sys.executable, str(args.scripts / "emphasis.py"), str(directory / "plain.html"),
             "--keyword", review["keyword"], "--theme", "swell", "--out", str(marked_file)],
            cwd=directory, env=env, capture_output=True, text=True, check=True,
        )
        require(re.search(r"^EMPHASIS_OK 太字=[1-9]\d* 蛍光ペン=[1-9]\d* ", emphasis.stdout, re.M),
                "The independent emphasis check did not pass.")
        marked = marked_file.read_text(encoding="utf-8").split("\n", 1)[1].strip()
        require(marked == raw.strip(), "The approved emphasis does not reproduce the saved draft.")
        validation = [
            sys.executable, str(args.kit / "gpt_article_check.py"), str(args.scripts), str(final_file),
            "--keyword", review["keyword"], "--type", review["type"], "--facts", str(directory / "facts.md"),
            "--research-log", str(directory / "research.log"), "--image-roles", str(directory / "image-roles.json"),
            "--featured-media", str(post["featured_media"]),
        ]
        for url in review.get("official_links", []):
            validation.extend(("--official-link", url))
        for introduction in review.get("school_introductions", []):
            validation.extend(("--school-introduction", introduction["heading"],
                               "--venue-capture-id", str(introduction["media_id"])))
        validated = subprocess.run(validation, capture_output=True, cwd=directory, env=env, text=True)
        if validated.returncode:
            raise SystemExit(validated.stdout + validated.stderr)
        mandatory = [r"^ARTICLE_CHECK_OK chars=[1-9]\d{3,}$", r"^RESEARCH_OK$", r"^PROSE_OK$",
                     r"^SCORE (9\d|100)/100 PASS\b", r"^STRICT_SCORE ([89]\d|100)$",
                     r"くり返しが無い:\s*(1[1-5])/15"]
        require(all(re.search(pattern, validated.stdout, re.M) for pattern in mandatory),
                "Not every mandatory official check reports a pass.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("bundle", "kit", "scripts", "state", "reviewer-public-key", "release-private-key", "out"):
        parser.add_argument(f"--{arg}", required=True, type=lambda s: Path(s).resolve())
    parser.add_argument("--site", required=True)
    args = parser.parse_args()
    site = args.site.rstrip("/")
    hostname = urlsplit(site)
    require(hostname.scheme == "https" and hostname.netloc and not hostname.path
            and not hostname.username and not hostname.password and not hostname.query and not hostname.fragment,
            "Use a verified HTTPS WordPress site.")
    review, inputs = check_review(args.bundle, Ed25519PublicKey.from_public_bytes(key_bytes(args.reviewer_public_key)))
    require(review.get("site") == site and type(review.get("post_id")) is int and review["post_id"] > 0,
            "The trusted review is for a different WordPress post.")
    query = {"context": "edit", "_fields": "id,status,title,slug,categories,tags,featured_media,content,excerpt"}
    pid = review["post_id"]
    post = wordpress_read(site, f"posts/{pid}", query)
    require(post["id"] == pid and post["status"] == "draft" and revision(post) == review.get("revision"),
            "The signed review does not match the saved draft.")
    check_media(site, review, post, json.loads(inputs["image-roles.json"]))
    sys.path.insert(0, str(args.kit))
    from gpt_regional import before_write
    from types import SimpleNamespace
    wp = SimpleNamespace(base=site + '/wp-json/wp/v2', req=lambda *a, **kw: post)
    before_write(wp, f'/posts/{pid}', {'status':'publish'})
    run_validators(args, review, inputs, post)
    final = wordpress_read(site, f"posts/{pid}", query)
    require(final["status"] == "draft" and revision(final) == revision(post), "The draft changed during validation.")
    payload = json.dumps({
        "version": 1, "site": site, "id": pid, "profile": PROFILE, "action": "publish-draft",
        "expires": int(time.time()) + 300, "nonce": secrets.token_hex(24), "revision": revision(final),
    }, ensure_ascii=False, separators=(",", ":"))
    key = Ed25519PrivateKey.from_private_bytes(key_bytes(args.release_private_key))
    require(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw) != key_bytes(args.reviewer_public_key),
            "Review and release keys must be separate.")
    with open(args.out, "x", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
        json.dump({"manifest": payload, "signature": base64.b64encode(key.sign(payload.encode())).decode()}, output)
    print(f"RELEASE_SIGNED id={pid}")


if __name__ == "__main__":
    main()
