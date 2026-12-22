import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

export function AppointmentChart({
  data,
  height = 240,
}: {
  data: { status: string; count: number }[]
  height?: number
}) {
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ left: 4, right: 16 }}>
          <CartesianGrid horizontal={false} strokeDasharray="3 4" stroke="#dce5e9" />
          <XAxis type="number" hide />
          <YAxis type="category" dataKey="status" axisLine={false} tickLine={false} tick={{ fontSize: 11, fill: '#64748b' }} width={86} />
          <Tooltip
            contentStyle={{ borderRadius: 10, border: '1px solid #dbe4e8', fontSize: 12 }}
            cursor={{ fill: 'rgba(15, 118, 110, 0.06)' }}
          />
          <Bar dataKey="count" name="Appointments" fill="#0d2230" radius={[0, 6, 6, 0]} barSize={14} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
