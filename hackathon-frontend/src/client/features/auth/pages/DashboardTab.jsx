import { useMemo, useState } from 'react';
import {
    ActivityIcon,
    ArrowDownRightIcon,
    ArrowUpRightIcon,
    FileStackIcon,
    SaveIcon,
    UsersIcon,
} from 'lucide-react';
import {
    Area,
    AreaChart,
    Bar,
    BarChart,
    CartesianGrid,
    Cell,
    Pie,
    PieChart,
    XAxis,
    YAxis,
} from 'recharts';
import { useGetAdminChangesQuery, useGetAdminChangesStatsQuery } from '@/app/api/adminApi';
import { Card, CardContent, CardHeader, CardTitle } from '@/shared/components/ui/card';
import { Badge } from '@/shared/components/ui/badge';
import { Button } from '@/shared/components/ui/button';
import { ChartContainer, ChartTooltip, ChartTooltipContent } from '@/shared/components/ui/chart';
import { roleLabels } from '@/shared/hooks/useAuth';

const typeLabels = {
    product_info: 'Product Info',
    action_item: 'Action item',
    matrix_decision: 'Matrix decision',
    option: 'Field option',
    user: 'User account',
};
const actionLabels = {
    create: 'Create', update: 'Update', delete: 'Delete', status_change: 'Status change',
    role_change: 'Role change', approve: 'Approve', reject: 'Reject', disable: 'Disable',
    password_change: 'Password change', revise: 'Revise',
};
const chartColors = [
    'hsl(var(--chart-1))', 'hsl(var(--chart-2))', 'hsl(var(--chart-3))',
    'hsl(var(--chart-4))', 'hsl(var(--chart-5))',
];
const ranges = [
    { key: '7', label: '7 days', days: 7 },
    { key: '30', label: '30 days', days: 30 },
    { key: '90', label: '90 days', days: 90 },
];
const trendConfig = { count: { label: 'Changes', color: 'hsl(var(--chart-1))' } };

const prettyAction = (key) => actionLabels[key]
    || key.replace(/_/g, ' ').replace(/^./, (char) => char.toUpperCase());
const formatDay = (value) => new Date(`${value}T00:00:00`)
    .toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
const formatTime = (value) => new Date(value).toLocaleString(undefined, {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
});

function isoDaysAgo(days) {
    const target = new Date();
    target.setDate(target.getDate() - (days - 1));
    const pad = (value) => String(value).padStart(2, '0');
    return `${target.getFullYear()}-${pad(target.getMonth() + 1)}-${pad(target.getDate())}`;
}

function sumRange(series, start, end) {
    return series.slice(start, end).reduce((total, point) => total + point.count, 0);
}

function StatCard({ icon: Icon, label, value, hint, delta }) {
    const up = delta != null && delta >= 0;
    return <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">{label}</CardTitle>
            <Icon className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
        </CardHeader>
        <CardContent className="space-y-1">
            <div className="text-2xl font-semibold tabular-nums">{value ?? '—'}</div>
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
                {delta != null && <span className={`inline-flex items-center gap-0.5 ${up ? 'text-emerald-600' : 'text-destructive'}`}>
                    {up ? <ArrowUpRightIcon className="h-3 w-3" aria-hidden="true" /> : <ArrowDownRightIcon className="h-3 w-3" aria-hidden="true" />}
                    {`${up ? '+' : ''}${delta}% vs prior 7d`}
                </span>}
                {hint && <span>{hint}</span>}
            </div>
        </CardContent>
    </Card>;
}

export default function DashboardTab({ active }) {
    const [rangeKey, setRangeKey] = useState('30');
    const range = ranges.find((item) => item.key === rangeKey) ?? ranges[1];
    const params = { from: isoDaysAgo(range.days), days: range.days };
    const { data, isLoading, isError, refetch } = useGetAdminChangesStatsQuery(params, { skip: !active });
    const { data: recent, isLoading: loadingRecent } = useGetAdminChangesQuery({ limit: 8 }, { skip: !active });

    const series = data?.by_day ?? [];
    const lastWeek = useMemo(() => sumRange(series, -7, series.length), [series]);
    const priorWeek = useMemo(() => sumRange(series, -14, -7), [series]);
    const delta = priorWeek > 0 ? Math.round(((lastWeek - priorWeek) / priorWeek) * 100) : null;
    const busiest = series.reduce((best, point) => (point.count > (best?.count ?? -1) ? point : best), null);

    const typeData = (data?.by_type ?? []).map((row, index) => ({
        key: row.key, label: typeLabels[row.key] || row.key, count: row.count,
        fill: chartColors[index % chartColors.length],
    }));
    const actionData = (data?.by_action ?? []).slice(0, 5)
        .map((row, index) => ({ name: prettyAction(row.key), value: row.count, fill: chartColors[index % chartColors.length] }));
    const topUsers = data?.top_users ?? [];
    const maxUserCount = topUsers[0]?.count || 1;

    if (isLoading) return <p role="status" className="text-sm text-muted-foreground">Loading dashboard...</p>;
    if (isError) return <div role="alert" className="text-sm text-destructive">
        Could not load dashboard. <Button type="button" variant="outline" size="sm" onClick={refetch}>Retry</Button>
    </div>;

    return <section aria-label="Activity dashboard" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">Activity captured from the change log.</p>
            <div className="inline-flex overflow-hidden rounded-md border" role="group" aria-label="Date range">
                {ranges.map((item) => <Button key={item.key} type="button" size="sm" variant={item.key === rangeKey ? 'default' : 'ghost'}
                    className="rounded-none border-0" aria-pressed={item.key === rangeKey} onClick={() => setRangeKey(item.key)}>
                    {item.label}
                </Button>)}
            </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard icon={ActivityIcon} label="Total changes" value={data?.total} hint={`${data?.events ?? 0} save events`} />
            <StatCard icon={UsersIcon} label="Contributors" value={data?.users} hint={`${data?.entities ?? 0} tickets touched`} />
            <StatCard icon={SaveIcon} label="Changes last 7 days" value={lastWeek} delta={delta} />
            <StatCard icon={FileStackIcon} label="Busiest day" value={busiest?.count ?? 0} hint={busiest ? formatDay(busiest.date) : 'No activity yet'} />
        </div>

        <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
                <CardHeader><CardTitle className="text-base">Change volume</CardTitle></CardHeader>
                <CardContent>
                    {series.length ? <ChartContainer config={trendConfig} className="h-64 w-full">
                        <AreaChart data={series} margin={{ left: 4, right: 8, top: 8 }}>
                            <defs><linearGradient id="fillCount" x1="0" y1="0" x2="0" y2="1">
                                <stop offset="5%" stopColor="var(--color-count)" stopOpacity={0.35} />
                                <stop offset="95%" stopColor="var(--color-count)" stopOpacity={0.02} />
                            </linearGradient></defs>
                            <CartesianGrid vertical={false} />
                            <XAxis dataKey="date" tickLine={false} axisLine={false} tickMargin={8} minTickGap={24} tickFormatter={formatDay} />
                            <YAxis tickLine={false} axisLine={false} width={28} allowDecimals={false} />
                            <ChartTooltip content={<ChartTooltipContent />} labelFormatter={formatDay} />
                            <Area dataKey="count" type="monotone" stroke="var(--color-count)" strokeWidth={2} fill="url(#fillCount)" />
                        </AreaChart>
                    </ChartContainer> : <p className="py-12 text-center text-sm text-muted-foreground">No changes in this range.</p>}
                </CardContent>
            </Card>

            <Card>
                <CardHeader><CardTitle className="text-base">By action</CardTitle></CardHeader>
                <CardContent>
                    {actionData.length ? <ChartContainer config={{ value: { label: 'Changes' } }} className="mx-auto h-64 w-full">
                        <PieChart>
                            <ChartTooltip content={<ChartTooltipContent nameKey="name" />} />
                            <Pie data={actionData} dataKey="value" nameKey="name" innerRadius={55} outerRadius={90} paddingAngle={2} strokeWidth={0}>
                                {actionData.map((entry) => <Cell key={entry.name} fill={entry.fill} />)}
                            </Pie>
                        </PieChart>
                    </ChartContainer> : <p className="py-12 text-center text-sm text-muted-foreground">No changes in this range.</p>}
                    <ul className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
                        {actionData.map((entry) => <li key={entry.name} className="flex items-center gap-2">
                            <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: entry.fill }} /> {entry.name}
                        </li>)}
                    </ul>
                </CardContent>
            </Card>
        </div>

        <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
                <CardHeader><CardTitle className="text-base">By entity type</CardTitle></CardHeader>
                <CardContent>
                    {typeData.length ? <ChartContainer config={{ count: { label: 'Changes' } }} className="h-64 w-full">
                        <BarChart data={typeData} margin={{ left: 4, right: 8, top: 8 }}>
                            <CartesianGrid vertical={false} />
                            <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} interval={0} />
                            <YAxis tickLine={false} axisLine={false} width={28} allowDecimals={false} />
                            <ChartTooltip content={<ChartTooltipContent />} />
                            <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                                {typeData.map((entry) => <Cell key={entry.key} fill={entry.fill} />)}
                            </Bar>
                        </BarChart>
                    </ChartContainer> : <p className="py-12 text-center text-sm text-muted-foreground">No changes in this range.</p>}
                </CardContent>
            </Card>

            <Card>
                <CardHeader><CardTitle className="text-base">Top contributors</CardTitle></CardHeader>
                <CardContent className="space-y-3">
                    {topUsers.length ? topUsers.map((user) => <div key={user.key} className="space-y-1">
                        <div className="flex items-center justify-between gap-2 text-sm">
                            <span className="flex min-w-0 items-center gap-2">
                                <span className="truncate font-medium">{user.key}</span>
                                <Badge variant="secondary">{roleLabels[user.role] || user.role || '—'}</Badge>
                            </span>
                            <span className="tabular-nums text-muted-foreground">{user.count}</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-secondary">
                            <div className="h-full rounded-full bg-primary" style={{ width: `${Math.round((user.count / maxUserCount) * 100)}%` }} />
                        </div>
                    </div>) : <p className="py-8 text-center text-sm text-muted-foreground">No contributors in this range.</p>}
                </CardContent>
            </Card>
        </div>

        <Card>
            <CardHeader><CardTitle className="text-base">Recent activity</CardTitle></CardHeader>
            <CardContent>
                {loadingRecent ? <p className="text-sm text-muted-foreground">Loading…</p>
                    : (recent?.items ?? []).length ? <ul className="divide-y">
                        {(recent?.items ?? []).map((row) => <li key={row.change_id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                            <time className="w-36 shrink-0 text-muted-foreground" dateTime={row.changed_at}>{formatTime(row.changed_at)}</time>
                            <span className="font-medium">{row.username}</span>
                            <Badge variant="outline">{typeLabels[row.entity_type] || row.entity_type}</Badge>
                            <span className="text-muted-foreground">{actionLabels[row.action] || prettyAction(row.action)}</span>
                            <span className="truncate text-muted-foreground">{row.ticket_label || row.entity_id}</span>
                        </li>)}
                    </ul> : <p className="text-sm text-muted-foreground">No activity recorded yet.</p>}
            </CardContent>
        </Card>
    </section>;
}
