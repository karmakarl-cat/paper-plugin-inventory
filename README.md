# Paper Plugin Inventory

Review a Paper server's plugin directory before a restart or migration. The CLI inventories the names and versions declared by local JARs, reports missing required plugins, and flags duplicate providers and overlapping declared commands or aliases.

## Usage

Requires Python 3.11+.

~~~sh
python -m pip install -r requirements.txt
python -m plugin_inventory path/to/plugins
python -m unittest -v
~~~

Exit status 0 means no findings, 1 means at least one finding, and 2 means the input directory could not be inspected. Reports are JSON on standard output.

The inventory prefers paper-plugin.yml when both descriptor types occur in one JAR. It recognizes legacy depend and softdepend fields and the Paper bootstrap and server dependency groups. The provides field counts as an alternate dependency name. Commands and aliases are static declarations from plugin.yml, so dynamically registered commands are outside the report. An overlap is a review item and may be intentional.

The CLI reads only the archive's root descriptor and never loads plugin code or extracts files. Its output includes local JAR basenames and declared metadata, so review it before sharing.

[Paper plugin descriptors](https://docs.papermc.io/paper/dev/plugin-yml/) · [Paper plugin dependency groups](https://docs.papermc.io/paper/dev/getting-started/paper-plugins/)
