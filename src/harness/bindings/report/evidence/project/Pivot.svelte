<!-- A cross table with totals. Evidence has no such component. -->
<script context="module">
	export const evidenceInclude = true;
</script>

<script>
	import { QueryLoad } from '@evidence-dev/core-components';
	import { fmt } from '@evidence-dev/component-utilities/formatting';

	export let data;
	/** @type {{field: string, label: string}[]} */
	export let rows = [];
	/** @type {{field: string, label: string}[]} */
	export let columns = [];
	/** @type {{field: string, label: string, fmt?: string}[]} */
	export let values = [];
	export let total = 'Total';
	export let empty = 'No data';

	const text = (value) => (value === null || value === undefined ? '' : String(value));
	const keyOf = (record, fields) => JSON.stringify(fields.map((item) => text(record[item.field])));
	const isTrue = (value) => Number(value) === 1;

	function layout(records) {
		const down = new Map();
		const across = new Map();
		const cells = new Map();
		for (const record of records) {
			const row = isTrue(record.total_of_columns) ? 'total' : keyOf(record, rows);
			const column = isTrue(record.total_of_rows) ? 'total' : keyOf(record, columns);
			if (!down.has(row)) down.set(row, record);
			if (!across.has(column)) across.set(column, record);
			cells.set(row + column, record);
		}
		const last = (entries) => {
			const list = [...entries];
			return [...list.filter(([key]) => key !== 'total'), ...list.filter(([key]) => key === 'total')];
		};
		return { down: last(down), across: last(across), cells };
	}

	const shown = (value, format) =>
		value === null || value === undefined ? '' : format ? fmt(value, format) : String(value);
</script>

<QueryLoad {data} let:loaded>
	<p slot="empty">{empty}</p>
	{@const table = layout(Array.from(loaded ?? []))}
	<div style="overflow-x: auto" class="my-4 text-sm">
		<table style="border-collapse: collapse; font-variant-numeric: tabular-nums">
			<thead>
				{#each columns as level}
					<tr>
						{#if rows.length > 1}<th colspan={rows.length - 1}></th>{/if}
						{#if rows.length}<th style="text-align: left; padding: 2px 10px">{level.label}</th>{/if}
						{#each table.across as [key, record]}
							<th colspan={values.length} style="padding: 2px 10px">
								{key === 'total' ? total : text(record[level.field])}
							</th>
						{/each}
					</tr>
				{/each}
				<tr style="border-bottom: 1px solid currentColor">
					{#each rows as item}<th style="text-align: left; padding: 2px 10px">{item.label}</th>{/each}
					{#each table.across as _}
						{#each values as item}
							<th style="text-align: right; padding: 2px 10px">{item.label}</th>
						{/each}
					{/each}
				</tr>
			</thead>
			<tbody>
				{#each table.down as [key, record]}
					<tr style={key === 'total' ? 'font-weight: bold; border-top: 1px solid currentColor' : ''}>
						{#each rows as item, at}
							<td style="padding: 2px 10px">
								{key === 'total' ? (at === 0 ? total : '') : text(record[item.field])}
							</td>
						{/each}
						{#each table.across as [column]}
							{#each values as item}
								<td
									style="text-align: right; padding: 2px 10px; font-weight: {column === 'total'
										? 'bold'
										: 'inherit'}"
								>
									{shown(table.cells.get(key + column)?.[item.field], item.fmt)}
								</td>
							{/each}
						{/each}
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
</QueryLoad>
