# shellcheck shell=bash disable=SC2016 # commands for the machine are in single quotes, to expand there
# Sourced by the parts that put a release's containers in place anew (after lib.sh).
#
# the_cards_are_served DIR: Home Assistant serves each file of the fonts beside the cards, and
# each of the cards of the checkout in DIR at the
# address the resource list of its configuration.yaml names, with exactly the checkout's bytes
# (work package 70). Everything comes from the checkout on the machine: nothing is fetched.
the_cards_are_served() {
  vm "cd $1 && for file in homeassistant/www/*.js; do
        url=/local/cave/\${file##*/}?v=\$(sha256sum \$file | cut -c1-12)
        grep -qF \"url: \$url\" homeassistant/configuration.yaml || exit 1
        curl -sf http://127.0.0.1:8123\$url | cmp - \$file || exit 1
        echo served \$url
      done
      for file in homeassistant/www/fonts/*; do
        url=/local/cave/fonts/\${file##*/}
        curl -sf http://127.0.0.1:8123\$url | cmp - \$file || exit 1
        echo served \$url
      done"
}
