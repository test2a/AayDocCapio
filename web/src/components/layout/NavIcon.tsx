import {
  Activity,
  Circle,
  Download,
  FileText,
  Folder,
  HelpCircle,
  Landmark,
  LayoutDashboard,
  Mail,
  Percent,
  Receipt,
  Scale,
  Settings,
  Users,
  type LucideIcon,
} from "lucide-react";

/** Maps the icon names served by GET /api/nav to Lucide components. */
const iconMap: Record<string, LucideIcon> = {
  "layout-dashboard": LayoutDashboard,
  dashboard: LayoutDashboard,
  settings: Settings,
  users: Users,
  user: Users,
  clients: Users,
  client: Users,
  download: Download,
  downloads: Download,
  folder: Folder,
  files: Folder,
  "file-text": FileText,
  receipt: Receipt,
  "income-tax": Landmark,
  landmark: Landmark,
  gst: Receipt,
  tds: Percent,
  percent: Percent,
  litigation: Scale,
  scale: Scale,
  mail: Mail,
  "mail-docs": Mail,
  activity: Activity,
  "activity-log": Activity,
  help: HelpCircle,
  circle: Circle,
};

export function navIconComponent(name: string): LucideIcon {
  return iconMap[name.trim().toLowerCase()] ?? Circle;
}

export function NavIcon({
  name,
  className,
}: {
  name: string;
  className?: string;
}) {
  const Icon = navIconComponent(name);
  return <Icon className={className} aria-hidden="true" />;
}
