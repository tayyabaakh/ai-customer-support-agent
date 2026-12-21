import type { ReactNode } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import { humanize } from '@/lib/format';
import type { TicketMetrics } from '@/lib/ticket-metrics';

const PIE_COLORS = ['#4676d7', '#4b9b8b', '#d2a24d', '#8a73c3', '#8492a6'];

function ChartCard({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm">{title}</CardTitle>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

export function TicketDistributionCharts({
  metrics,
}: {
  metrics: TicketMetrics;
}) {
  const statusData = Object.entries(metrics.byStatus).map(([name, count]) => ({
    name: humanize(name),
    count,
  }));
  const priorityData = Object.entries(metrics.byPriority).map(
    ([name, count]) => ({ name: humanize(name), count }),
  );
  const sourceData = Object.entries(metrics.bySource).map(([name, count]) => ({
    name: humanize(name),
    count,
  }));

  return (
    <div className="grid gap-4 xl:grid-cols-3">
      <ChartCard title="Tickets by status">
        {metrics.loaded ? (
          <ResponsiveContainer height={230} width="100%">
            <PieChart>
              <Pie
                cx="50%"
                cy="50%"
                data={statusData}
                dataKey="count"
                innerRadius={55}
                nameKey="name"
                outerRadius={82}
                paddingAngle={3}
              >
                {statusData.map((entry, index) => (
                  <Cell
                    fill={PIE_COLORS[index % PIE_COLORS.length]}
                    key={entry.name}
                  />
                ))}
              </Pie>
              <Tooltip />
            </PieChart>
          </ResponsiveContainer>
        ) : (
          <ChartEmpty />
        )}
      </ChartCard>

      <ChartCard title="Tickets by priority">
        {metrics.loaded ? (
          <ResponsiveContainer height={230} width="100%">
            <BarChart data={priorityData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
              <CartesianGrid stroke="#e9edf3" strokeDasharray="3 3" vertical={false} />
              <XAxis axisLine={false} dataKey="name" tickLine={false} tick={{ fontSize: 11 }} />
              <YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fontSize: 11 }} />
              <Tooltip />
              <Bar dataKey="count" fill="#527bd2" radius={[5, 5, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <ChartEmpty />
        )}
      </ChartCard>

      <ChartCard title="Tickets by source">
        {metrics.loaded ? (
          <ResponsiveContainer height={230} width="100%">
            <BarChart data={sourceData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
              <CartesianGrid stroke="#e9edf3" strokeDasharray="3 3" vertical={false} />
              <XAxis axisLine={false} dataKey="name" tickLine={false} tick={{ fontSize: 11 }} />
              <YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fontSize: 11 }} />
              <Tooltip />
              <Bar dataKey="count" fill="#3c9684" radius={[5, 5, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <ChartEmpty />
        )}
      </ChartCard>
    </div>
  );
}

function ChartEmpty() {
  return (
    <div className="grid h-[230px] place-items-center text-xs text-muted-foreground">
      No ticket data available.
    </div>
  );
}
