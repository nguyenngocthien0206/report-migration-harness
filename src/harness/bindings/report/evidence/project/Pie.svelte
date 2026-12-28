<!-- A pie of one number per name. Evidence has no such component. -->
<script context="module">
	export const evidenceInclude = true;
</script>

<script>
	import { ECharts, QueryLoad } from '@evidence-dev/core-components';
	import { fmt as formatted } from '@evidence-dev/component-utilities/formatting';

	export let data;
	export let x;
	export let y;
	export let title = '';
	export let fmt = undefined;

	const config = (records) => ({
		title: { text: title },
		tooltip: { valueFormatter: (value) => (fmt ? formatted(value, fmt) : String(value)) },
		series: [
			{ type: 'pie', data: records.map((item) => ({ name: String(item[x]), value: item[y] })) }
		]
	});
</script>

<QueryLoad {data} let:loaded>
	<ECharts config={config(Array.from(loaded ?? []))} />
</QueryLoad>
