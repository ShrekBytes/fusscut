import json
from functools import lru_cache

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from .. import pictures, rules, scope
from ..icons import ICONS, ITEM_ICONS
from ..models import HUES
from ..stationery import DUE_SOON

register = template.Library()


@register.simple_tag
def ic(name, size=20):
    return mark_safe(
        f'<svg class="i" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>'
    )


@register.simple_tag
@lru_cache(maxsize=4)
def logo_inline(version):
    """The office logo for the sidebar and tab icon, inside the page itself: fetched as a file, it showed a
    moment after the rest of each new page. Twice the size it is shown at; `version` changes with the picture."""
    return pictures.data_uri(scope.logo(), (192, 56))


@register.simple_tag
def datepicker(from_today=False):
    """What app.js needs to turn a date field into the app's calendar: today and the weekend as the office
    counts them, the day its weeks start on, its holidays and its extra working days. Weekdays are JavaScript's: Sunday=0."""
    office, today = rules.office(), rules.today().isoformat()
    names = {d.isoformat(): name for d, name in scope.holiday_names().items()}
    return format_html('data-dp data-today="{}" data-first="{}" data-weekend="{}" data-holidays="{}" data-extra="{}"{}',
                       today, (office.first + 1) % 7, ",".join(str((d + 1) % 7) for d in sorted(office.weekend)),
                       json.dumps(names, ensure_ascii=False), ",".join(sorted(d.isoformat() for d in office.extra)),
                       format_html(' data-min="{}"', today) if from_today else "")


@register.simple_tag(takes_context=True)
def av(context, person, cls=""):
    """Initials on the person's hue, or their photo when the viewer may see it."""
    request = context.get("request")
    if person.photo_v and request and scope.may_see_profile(request.user, person.pk):
        return format_html('<span class="av {} {}" aria-hidden="true"><img src="/profile/{}/photo/?v={}" alt=""></span>',
                           person.colour, cls, person.pk, person.photo_v)
    return format_html('<span class="av {} {}" aria-hidden="true">{}</span>', person.colour, cls, person.initials)


@register.simple_tag(takes_context=True)
def my_av(context):
    """Your own avatar in the sidebar and top bar, on every page: like the logo, its photo is inside the page,
    so it never shows after the rest. Not kept between requests: a removed photo's version number is used again."""
    me = context["request"].user
    if not me.photo_v:
        return av(context, me)
    return format_html('<span class="av {}" aria-hidden="true"><img src="{}" alt=""></span>',
                       me.colour, pictures.data_uri(scope.photo(me, me.pk), (96, 96), "JPEG"))


@register.simple_tag
def item_icon(name):
    return mark_safe('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
                     f'stroke-linejoin="round" aria-hidden="true">{ITEM_ICONS[name]}</svg>')


@register.simple_tag
def ip(item, cls=""):
    """An item's picture, or its icon in the item's colour."""
    if item.picture_v:
        return format_html('<span class="ip {}" aria-hidden="true"><img src="/stationery/items/{}/picture/?v={}" alt=""></span>',
                           cls, item.pk, item.picture_v)
    return format_html('<span class="ip tint {}" style="--h:{}" aria-hidden="true">{}</span>', cls, item.colour,
                       item_icon(item.icon))


@register.simple_tag
def cat_icon(cat, n):
    """A category's icon; the colours go in order down the list."""
    return format_html('<span class="ip tint s" style="--h:var(--hue-{})" aria-hidden="true">{}</span>', HUES[n % len(HUES)],
                       item_icon(cat["icon"]))


@register.filter
def amount(n, unit):
    """'2 reams', or '2' for single things."""
    from ..stationery import amount
    return amount(n, unit)


@register.filter
def units(n, unit):
    """The unit alone, as that many take it: 'reams'."""
    from ..stationery import units
    return units(n, unit)


@register.filter
def shortday(dt):
    """'07 Dec', with the year when it isn't this one."""
    return _with_year(rules.local(dt).date())


@register.filter
def mark(text, q):
    """The text with each match of the search (any case) highlighted; everything else stays escaped."""
    text = str(text)
    if not q:
        return text
    out, low, ql, i = [], text.lower(), q.lower(), 0
    while (j := low.find(ql, i)) != -1:
        out.append(format_html("{}<mark>{}</mark>", text[i:j], text[j:j + len(q)]))
        i = j + len(q)
    out.append(format_html("{}", text[i:]))
    return mark_safe("".join(out))


@register.filter
def t(m):
    return "" if m is None else rules.fmt_t(m)


@register.filter
def th(m):
    """Big hanging time: 9:45<small>am</small>."""
    h, mm = divmod(m, 60)
    if not rules.H12.get():
        return rules.fmt_t(m)
    return format_html("{}:{}<small>{}</small>", (h + 11) % 12 + 1, f"{mm:02d}", "am" if h < 12 else "pm")


@register.filter
def dur(m):
    return rules.fmt_d(m)


@register.filter
def hm(m):
    """A duration where there is no room for units: '6:55', '0:30', '0'."""
    return "{}:{:02d}".format(*divmod(round(m), 60)) if m else "0"


@register.filter
def atbreak(email):
    """An email that breaks before its @ when it does not fit, not in the middle of a word."""
    return format_html("{}<wbr>{}{}", *str(email).rpartition("@"))


@register.filter
def days(n):
    """Leave days: '7½', '½', '3'."""
    from ..leave import fmt_days
    return fmt_days(n)


@register.filter
def daycls(d):
    """A date tile's weekday colour classes."""
    return rules.day_cls(d)


@register.filter
def gap(m):
    return rules.fmt_d(m).replace("m", " min")


@register.filter
def at(dt):
    """'Today 3:06 pm', 'Yesterday 8:12 pm', 'Tuesday 9:00 am', '12 Nov 4:20 pm'."""
    lt = rules.local(dt)
    n = (rules.today() - lt.date()).days
    d = "Today" if n == 0 else "Yesterday" if n == 1 else rules.WD[lt.weekday()] if 1 < n < 7 else rules.short(lt.date())
    return f"{d} {rules.fmt_t(lt.hour * 60 + lt.minute)}"


@register.filter
def clock(dt):
    """The time of a moment in the office: '2:15 pm'."""
    lt = rules.local(dt)
    return rules.fmt_t(lt.hour * 60 + lt.minute)


@register.simple_tag
def form_vals(v, e=None):
    """Values for the entry form: what was typed if the last save failed, else the entry or sensible defaults."""
    f = v.form
    mine = f.get("for") == (e.id if e else "new")
    if e:
        out = {"s": rules.fmt_t(e.start), "e": rules.fmt_t(e.end), "d": e.text, "k": str(e.task_id or ""),
               "id": f"q-{e.id}"}
    else:
        out = {"s": v.form_start, "e": "", "d": "", "k": "", "id": "q-new"}
    if mine:
        out.update({k: f[k] for k in ("s", "e", "d", "k") if k in f}, err=f.get("err"), field=f.get("field"))
    return out


@register.filter
def longday(d):
    """'Wed 16 Dec'."""
    return f"{rules.WS[d.weekday()]} {rules.short(d)}"


@register.simple_tag
def due(t, near=False):
    """When a task is due, as the task lists and page show it: done, overdue, due soon or a plain date.
    `near`: only what the date beside it does not say already."""
    if t.status == "done":
        return format_html('<span class="due">Done{}</span>', f" {rules.short(t.done_on)}" if t.done_on else "")
    n = (t.due - rules.today()).days
    if n < 0:
        return format_html('<span class="due late">Overdue {} day{}</span>', -n, "s" if n < -1 else "")
    if n <= 1:
        return format_html('<span class="due soon">Due {}</span>', "today" if n == 0 else "tomorrow")
    if near:
        return ""
    return format_html('<span class="due"><span class="dw">Due </span>{} {}</span>', rules.WS[t.due.weekday()], rules.short(t.due))


def _with_year(d):
    return rules.short(d) + ("" if d.year == rules.today().year else f" {d.year}")


@register.simple_tag
def item_due(item, short=False):
    """What is due on an item and when: late, soon or a plain date. `short`: only the date."""
    n, day = (item.due - rules.today()).days, _with_year(item.due)
    if short:
        text = day
    elif item.due_kind == "expires":
        text = f"Expired {day}" if n < 0 else "Expires today" if n == 0 else f"Expires {day}"
    else:
        what = item.get_due_kind_display()
        text = f"{what} overdue since {day}" if n < 0 else f"{what} due today" if n == 0 else f"{what} due {day}"
    return format_html('<span class="due{}">{}{}</span>', " late" if n < 0 else " soon" if n <= DUE_SOON else "", text,
                       mark_safe('<span class="sr"> overdue</span>') if short and n < 0 else "")


@register.filter
def can_open(t, user):
    """{% if e.task|can_open:user %}: the task leads to its page only for those `scope` lets open it."""
    return scope.may_open_task(user, t)
