# Plugs region dashboard (Claude artifact) rebuilt on the live Plugs table.
# Follows refs/dashboards.md and the MCP server's claude-dashboard-to-sigma guide.
BG = '#f9f9f7'
PANEL = '#ffffff'
FG = '#0b0b0b'
MUTED = '#898781'
LINE = '#e7e7e7'
C1 = '#2a78d6'
C2 = '#9ec5f0'
RADIUS = 'pill'

theme = sigma.workbook.theme()
theme.set_canvas_color(BG)
theme.set_text_color(FG)
theme.set_title_color(FG)
theme.set_highlight_color(FG)
theme.set_surface_color('#8c8c8c')
theme.set_text_font('System UI')
theme.set_data_font('System UI')
theme.set_max_page_width(1120)
theme.set_categorical_scheme([C1, C2])

old_pages = sigma.workbook.list_pages()
page = sigma.workbook.add_page('Sales by Region')
data_page = sigma.workbook.add_page('Data')
data_page.set_visibility(False)

orders = data_page.add_table(sigma.data.source.warehouse_table('<PLUGS_TABLE_INODE_ID>'))
orders.set_name('Plugs order lines')
orders.set_frame(1, 1, 24, 12)
price = orders.get_column_by_name('Price')
qty = orders.get_column_by_name('Quantity')
cost = orders.get_column_by_name('Cost')
rev = orders.add_column('Line revenue', sigma.formula.multiply(price, qty))
orders.add_column('Line profit', sigma.formula.multiply(sigma.formula.subtract(price, cost), qty))

brands = data_page.add_table(orders.to_source())
brands.set_name('Top 5 brands')
brands.set_frame(1, 13, 24, 12)
brands.set_groupings([brands.get_column_by_name('Brand')])
lv = brands.list_groupings()[0]
brand_rev = lv.set_calculation('Brand revenue', sigma.formula.sum(brands.get_column_by_name('Line revenue')))
brand_rev.set_filter(sigma.filter.top_n(5))

tb = page.add_container()
tb.set_frame(1, 1, 24, 2)
tb.set_column_density('high')
tb.set_padding(False)
tb.set_gap(False)
tb.set_background_color(None)
tb.set_border(None)
title = tb.add_text('<span style="font-size: 28px; color: ' + FG + '">**Plugs Electronics — Sales by Region**</span>')
title.set_frame(1, 1, 24, 2)

bc = page.add_bar_chart(orders.to_source())
bc.set_frame(1, 3, 24, 16)
bc.set_name('Revenue and profit by region')
bts = bc.title_style()
bts.set_visible(True)
bts.set_font_size(15)
bts.set_bold(True)
bts.set_color(FG)
bds = bc.description()
bds.set_text('All-time totals, live from the Plugs order lines.')
bds.set_font_size(12)
bds.set_color(MUTED)
bds.set_position('below')
bc.set_background_color(PANEL)
bc.set_border(sigma.border.solid(width=1, color=LINE, radius=RADIUS))
bc.set_dimension(bc.get_column_by_name('Store Region'))
bc.set_series([
    (sigma.formula.sum(bc.get_column_by_name('Line revenue')), 'Revenue'),
    (sigma.formula.sum(bc.get_column_by_name('Line profit')), 'Profit'),
])
series = bc.list_series()
for s in series:
    s.set_format('currency_si', 1, '$')
bc.set_series_color(series[0], C1)
bc.set_series_color(series[1], C2)
bc.set_stacking('none')
bc.set_sort_by_series('dimension', series[0], ascending=False)
bc.set_gap('large')
bc.dimension_axis().set_label_angle(0)
bc.dimension_axis().set_marks('none')
bc.dimension_axis().set_label_color(MUTED)
bc.dimension_axis().set_label_font_size(12)
bc.value_axis().set_marks('grid')
bc.value_axis().set_label_color(MUTED)
bc.value_axis().set_label_font_size(12)
vs = bc.value_axis().scale()
if isinstance(vs, LinearScale):
    vs.set_show_zero(True)
bc.legend().set_position('top-left')

hb = page.add_bar_chart(brands.to_source())
hb.set_frame(1, 19, 24, 14)
hb.set_name('Top 5 brands by revenue')
hts = hb.title_style()
hts.set_visible(True)
hts.set_font_size(15)
hts.set_bold(True)
hts.set_color(FG)
hb.set_background_color(PANEL)
hb.set_border(sigma.border.solid(width=1, color=LINE, radius=RADIUS))
hb.set_orientation('horizontal')
hb.set_dimension(hb.get_column_by_name('Brand'))
hb.set_series([(sigma.formula.max(sigma.formula.number(hb.get_column_by_name('Brand revenue'))), 'Revenue')])
hs = hb.list_series()[0]
hs.set_format('currency_si', 1, '$')
hb.set_series_color(hs, C1)
hb.set_sort_by_series('dimension', hs, ascending=False)
hb.set_gap('large')
hb.dimension_axis().set_marks('none')
hb.dimension_axis().set_label_color(MUTED)
hb.dimension_axis().set_label_font_size(12)
hb.value_axis().set_marks('grid')
hb.value_axis().set_label_color(MUTED)
hb.value_axis().set_label_font_size(12)
hb.legend().set_visible(False)

for p in old_pages:
    p.delete()
print('page|' + page.id() + '|' + page.name())
print('page|' + data_page.id() + '|' + data_page.name())
print(page.id() + '|' + bc.id() + '|' + bc.name())
print(page.id() + '|' + hb.id() + '|' + hb.name())
print(data_page.id() + '|' + orders.id() + '|' + orders.name())
print(data_page.id() + '|' + brands.id() + '|' + brands.name())
