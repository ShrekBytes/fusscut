"""Items are sorted into categories. Every office starts with the same few, which its storekeeper may rename or delete;
items it already has are sorted by the words in their names, else by their icon. First aid and Other are not rows:
the first is `Item.first_aid`, the second no category. The mark for the first-aid box itself goes."""
import django.db.models.deletion
import django.db.models.functions.text
from django.db import migrations, models

ICONS = [("box", "Box"), ("pen", "Pen"), ("notebook", "Notebook"), ("paper", "Paper"), ("envelope", "Envelope"),
         ("folder", "Folder"), ("sticky", "Sticky notes"), ("clip", "Paper clip"), ("scissors", "Scissors"),
         ("tissue", "Tissue box"), ("calculator", "Calculator"), ("firstaid", "First aid"), ("cup", "Cup"),
         ("card", "Card"), ("fire", "Fire")]
# name, its icon, words that put an item there, and item icons that do. The first with a word wins, so a paper towel
# is Cleaning, a paper cup Kitchen and a paper clip Writing and desk.
START = [
    ("Fire safety", "fire", "fire extinguisher smoke detector alarm", ""),
    ("Cleaning", "tissue", "tissue towel dustbin bin soap cleaner detergent broom mop brush garbage trash freshener", "tissue"),
    ("Kitchen", "cup", "cup mug plate bowl spoon fork knife kettle coffee tea sugar milk biscuit snack water dispenser glass",
     ""),
    ("Cards", "card", "card", ""),
    ("Writing and desk", "pen", "pen pencil marker highlighter eraser sharpener ruler scissor scissors glue tape clip stapler "
     "staple pin punch calculator cutter correction stamp", "pen clip scissors calculator"),
    ("Paper and files", "folder", "paper file folder envelope notebook pad diary register binder note", "paper notebook "
     "envelope folder sticky"),
]


def place(name, icon):
    words = set()
    for w in name.lower().replace("-", " ").replace(",", " ").split():
        words |= {w, w.removesuffix("s"), w.removesuffix("es")}
    return (next((c for c, _, ws, _ in START if words & set(ws.split())), None)
            or next((c for c, _, _, icons in START if icon in icons.split()), None))


def forward(apps, schema_editor):
    Category, Item = apps.get_model("core", "Category"), apps.get_model("core", "Item")
    made = {name: Category.objects.create(name=name, icon=icon) for name, icon, _, _ in START}
    for i in Item.objects.filter(first_aid=False):
        c = place(i.name, i.icon)
        if c:
            i.category = made[c]
            i.save(update_fields=["category"])


class Migration(migrations.Migration):

    dependencies = [("core", "0025_activity_nameless")]

    operations = [
        migrations.CreateModel(
            name="Category",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=40)),
                ("icon", models.CharField(choices=ICONS, default="box", max_length=12)),
            ],
            options={"ordering": [django.db.models.functions.text.Lower("name"), "pk"]},
        ),
        migrations.AddConstraint("category", models.UniqueConstraint(django.db.models.functions.text.Lower("name"),
                                                                     name="one_category_per_name")),
        migrations.AlterField("item", "icon", models.CharField(choices=ICONS, default="box", max_length=12)),
        migrations.AddField("item", "category", models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="items", to="core.category")),
        migrations.RemoveField("item", "box"),
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
