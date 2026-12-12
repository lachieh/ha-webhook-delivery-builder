# Webhook Delivery Builder

Send HTTP requests on a schedule with JSON rendered from Home Assistant state.
Add one integration entry per delivery. Each entry has a status sensor and a
**Send now** button.

## Install

This integration targets Home Assistant 2026.10.4 or later.

For an accessible GitHub repository, open HACS, choose **Custom repositories**,
and add the repository URL with the **Integration** category. Download
**Webhook Delivery Builder** and restart Home Assistant.

For a local install, copy `custom_components/ha_webhook_delivery_builder` into
your Home Assistant configuration's `custom_components` directory and restart.
Use this route while the repository is private.

Open **Settings → Devices & services → Add integration** and search for
**Webhook Delivery Builder**. To edit a delivery, open its integration entry
and choose **Configure**.

## Delivery fields

| Field | Accepted values and defaults |
| --- | --- |
| Delivery name | Required. Names the entry and its entities. |
| Webhook URL | Required. HTTP or HTTPS URL without embedded credentials or a fragment. |
| HTTP method | POST (default), PUT or PATCH. |
| Headers | Optional list of name/value pairs. Content-Type defaults to `application/json`. Home Assistant sets Host, Content-Length and Transfer-Encoding. |
| JSON body template | Jinja that renders to valid JSON with the current Home Assistant state. Defaults to `{}`. |
| Delivery interval | 30–86,400 seconds. Defaults to 300 seconds. |
| Send on entity state changes | Optional list of entities. State or attribute changes also trigger delivery. |
| Entity change debounce | 1–300 seconds. Defaults to 10 seconds after the most recent change. |
| Request timeout | 1–120 seconds per attempt. Defaults to 10 seconds. |

The first scheduled send occurs after one interval. Each send renders the
current JSON once and uses that body for retries. Network failures, timeouts
and HTTP 5xx restart the request after 1 second and then after 2 seconds, for
at most three attempts total. HTTP 4xx end the send immediately. HTTP redirects
end the send at the original endpoint. Retrying can deliver a body more than
once if the receiver processed the first request before the connection failed.

The status sensor shows the latest HTTP code or `error`, plus the last attempt,
last success, a generic error message and the response time in milliseconds when
there is an HTTP response. Reloading the entry resets its status.

Header values are stored in the Home Assistant config entry and can be edited
from **Configure**. Treat your Home Assistant configuration and backups as
sensitive. Use HTTPS for destinations that receive credentials. Diagnostics
export the method, interval, debounce, timeout and delivery status.

## Send from an automation

Use the **Send now** button to render the configured template immediately. To
send from an automation or Developer Tools, use **Send webhook delivery**, which
takes a delivery config entry and an optional raw JSON body for a single send.
User-initiated calls to this action require administrator access.

```yaml
action: ha_webhook_delivery_builder.send
data:
  config_entry_id: YOUR_CONFIG_ENTRY_ID
  body: '{"refresh": true}'
```

Omit `body` to use the saved template. The action picker can select the entry.

## Example phone status webhook

Set the URL to `https://your-site.example/api/status` and add an
`Authorization` header with the value `Bearer <key>`. Enable battery level,
battery state and geocoded location in the Home Assistant Companion app.
Replace the three entity IDs below with the IDs from your instance. The
template reads the geocoded attributes used by iOS or Android and omits
unavailable values.

For privacy, send only city, region and country from the geocoded sensor.
The template never sends coordinates or a street address.

```jinja
{% set level = states('sensor.phone_battery_level') | int(none) %}
{% set power = states('sensor.phone_battery_state') | lower %}
{% set location = 'sensor.phone_geocoded_location' %}
{% set battery = {} %}
{% if level is not none and 0 <= level <= 100 %}
  {% set battery = dict(battery, level=level) %}
{% endif %}
{% if power in ['charging', 'full', 'discharging', 'not charging'] %}
  {% set battery = dict(battery, charging=power in ['charging', 'full']) %}
{% endif %}
{% set place = {} %}
{% if has_value(location) %}
  {% set city = state_attr(location, 'Locality') or state_attr(location, 'locality') %}
  {% set region = state_attr(location, 'Administrative Area') or state_attr(location, 'administrative_area') %}
  {% set country = state_attr(location, 'ISO Country Code') or state_attr(location, 'iso_country_code') %}
  {% if city %}{% set place = dict(place, city=city) %}{% endif %}
  {% if region %}{% set place = dict(place, region=region) %}{% endif %}
  {% if country %}{% set place = dict(place, country=country) %}{% endif %}
{% endif %}
{% set payload = dict(sentAt=utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')) %}
{% if battery %}{% set payload = dict(payload, battery=battery) %}{% endif %}
{% if place %}{% set payload = dict(payload, place=place) %}{% endif %}
{{ payload | to_json }}
```

## Development

```sh
uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked pytest --disable-socket --allow-unix-socket
```

CI runs tests and hassfest on private and public checkouts. The HACS action
rejects private repositories, so CI runs it when the repository is public.
The HACS workflow skips the brands check until brand assets are registered.
