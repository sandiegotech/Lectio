#!/usr/bin/env bash
# Publish books.sandiegotech.org: the stack, then the generated site, then the cache.
#
#   ./infra/deploy.sh          # stack + site
#   ./infra/deploy.sh --site   # site only
#
# The site is site/, written by `python3 tools/site.py --check` from content/. This
# script does not build it: run the generator first, and publish only if its check passes.
set -euo pipefail

STACK=sdit-books-web
REGION=us-west-2
DOMAIN=books.sandiegotech.org
# The sandiegotech.org certificate; it also covers *.sandiegotech.org.
CERT_ARN=arn:aws:acm:us-east-1:681432799403:certificate/59fb1783-88f3-4e97-a036-a48abcf4679b

cd "$(dirname "$0")"
SITE_ROOT="$(cd .. && pwd)/site"
[ -f "$SITE_ROOT/index.html" ] && [ -f "$SITE_ROOT/catalog.json" ] || {
  echo "error: no built site at $SITE_ROOT (run python3 tools/site.py --check)" >&2; exit 1; }

# Every image, stylesheet and script a page asks for must be a file in the built site.
# Stops the deploy (set -e) and names each bad reference. audio/ and motion/ are published
# separately (see below), so references into them are not looked for on disk.
echo "→ Checking image, stylesheet and script references"
python3 ./check_assets.py --root "$SITE_ROOT" --elsewhere audio motion

if [ "${1:-}" != "--site" ]; then
  echo "→ Deploying stack $STACK"
  aws cloudformation deploy --template-file template.yaml --stack-name "$STACK" --region "$REGION" \
    --no-fail-on-empty-changeset --parameter-overrides DomainName="$DOMAIN" CertificateArn="$CERT_ARN"
fi

stack_output() {
  aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
BUCKET=$(stack_output BucketName)
DIST_ID=$(stack_output DistributionId)
for v in BUCKET DIST_ID; do
  if [ -z "${!v}" ]; then echo "error: stack output for $v is empty" >&2; exit 1; fi
done

# Packs first, and never deleted: each has its fingerprint in its name, so it can be kept
# for a year, and an older catalog (or an older app) can still fetch the pack it names.
echo "→ Uploading packs"
aws s3 sync "$SITE_ROOT/packs" "s3://$BUCKET/packs" --region "$REGION" \
  --content-type "application/zip" --cache-control "public, max-age=31536000, immutable"

# Audio and cover loops are published separately and must survive site builds.
# Everything else mirrors the folder, so a page removed here leaves the site.
echo "→ Syncing site to s3://$BUCKET"
aws s3 sync "$SITE_ROOT" "s3://$BUCKET" --region "$REGION" --delete \
  --exclude "audio/*" --exclude "motion/*" --exclude "packs/*" --exclude ".DS_Store" --exclude "*/.DS_Store" \
  --exclude "*.md" --exclude "*.txt" --exclude "*.epub" --exclude "*.json" --exclude "*.xml"

# Text types are sent by name so each states its charset: the editions carry Greek,
# Hebrew and Chinese, and S3 would otherwise guess, or serve them as downloads.
send() {  # pattern, content type
  aws s3 sync "$SITE_ROOT" "s3://$BUCKET" --region "$REGION" --delete \
    --exclude "*" --include "$1" --exclude "audio/*" --exclude "motion/*" --exclude "packs/*" --content-type "$2"
}
echo "→ Uploading text, data and books"
send "*.md"   "text/markdown; charset=utf-8"
send "*.txt"  "text/plain; charset=utf-8"
send "*.json" "application/json; charset=utf-8"
send "*.xml"  "application/xml; charset=utf-8"
send "*.epub" "application/epub+zip"

echo "→ Invalidating CloudFront cache"
aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths "/*" --query 'Invalidation.Id' --output text
echo "Done: https://$DOMAIN"
