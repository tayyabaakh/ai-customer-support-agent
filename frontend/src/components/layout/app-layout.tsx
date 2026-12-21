import {
  BarChart3,
  BrainCircuit,
  ChevronDown,
  ChevronsLeft,
  ClipboardCheck,
  Headset,
  LayoutDashboard,
  LibraryBig,
  LogOut,
  Menu,
  PanelLeft,
  Ticket,
  X,
} from 'lucide-react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';

import { Avatar, AvatarFallback } from '@/components/ui/avatar';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { getInitials, humanize } from '@/lib/format';
import { useAuthStore } from '@/stores/auth-store';
import { useUiStore } from '@/stores/ui-store';

const navigation = [
  { label: 'Overview', path: '/', icon: LayoutDashboard, end: true },
  { label: 'Tickets', path: '/tickets', icon: Ticket },
  { label: 'AI classification', path: '/classification', icon: BrainCircuit },
  { label: 'Response approvals', path: '/approvals', icon: ClipboardCheck },
  { label: 'Knowledge base', path: '/knowledge', icon: LibraryBig },
  { label: 'Analytics', path: '/analytics', icon: BarChart3 },
];

function currentTitle(pathname: string): string {
  if (pathname.startsWith('/tickets/')) return 'Ticket details';
  return navigation.find((item) => item.path === pathname)?.label ?? 'Workspace';
}

export function AppLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const user = useAuthStore((state) => state.user);
  const clearSession = useAuthStore((state) => state.clearSession);
  const sidebarCollapsed = useUiStore((state) => state.sidebarCollapsed);
  const mobileNavigationOpen = useUiStore(
    (state) => state.mobileNavigationOpen,
  );
  const toggleSidebar = useUiStore((state) => state.toggleSidebar);
  const setMobileNavigationOpen = useUiStore(
    (state) => state.setMobileNavigationOpen,
  );
  const title = currentTitle(location.pathname);
  const initials = getInitials(user?.full_name ?? 'Support user');

  return (
    <div className="min-h-screen">
      {mobileNavigationOpen ? (
        <button
          aria-label="Close navigation"
          className="fixed inset-0 z-30 bg-slate-950/35 md:hidden"
          onClick={() => setMobileNavigationOpen(false)}
          type="button"
        />
      ) : null}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex flex-col bg-sidebar text-sidebar-foreground transition-[width,transform] duration-200 ${
          sidebarCollapsed ? 'w-[76px]' : 'w-64'
        } ${mobileNavigationOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0'}`}
      >
        <div className="flex h-[72px] items-center gap-3 border-b border-sidebar-border px-5">
          <div className="grid size-9 shrink-0 place-items-center rounded-xl bg-sidebar-primary text-sidebar-primary-foreground">
            <Headset aria-hidden="true" className="size-[18px]" />
          </div>
          {!sidebarCollapsed ? (
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold tracking-wide">
                Northstar
              </p>
              <p className="text-[11px] text-slate-400">Support workspace</p>
            </div>
          ) : null}
          <Button
            aria-label="Close navigation"
            className="ml-auto text-slate-300 hover:bg-sidebar-accent hover:text-white md:hidden"
            onClick={() => setMobileNavigationOpen(false)}
            size="icon"
            variant="ghost"
          >
            <X className="size-4" />
          </Button>
        </div>

        <nav aria-label="Main navigation" className="flex-1 space-y-1 px-3 py-5">
          <p
            className={`mb-3 px-3 text-[10px] font-semibold tracking-[0.16em] text-slate-400 uppercase ${
              sidebarCollapsed ? 'sr-only' : ''
            }`}
          >
            Workspace
          </p>
          {navigation.map(({ label, path, icon: Icon, end }) => (
            <NavLink
              aria-label={sidebarCollapsed ? label : undefined}
              className={({ isActive }) =>
                `group flex h-10 items-center gap-3 rounded-lg px-3 text-[13px] font-medium transition-colors ${
                  isActive
                    ? 'bg-sidebar-accent text-white shadow-sm'
                    : 'text-slate-300 hover:bg-sidebar-accent/70 hover:text-white'
                } ${sidebarCollapsed ? 'justify-center px-0' : ''}`
              }
              end={end}
              key={path}
              onClick={() => setMobileNavigationOpen(false)}
              title={sidebarCollapsed ? label : undefined}
              to={path}
            >
              <Icon aria-hidden="true" className="size-[17px] shrink-0" />
              {!sidebarCollapsed ? <span>{label}</span> : null}
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-sidebar-border p-3">
          <div className={`flex items-center gap-3 rounded-lg px-2 py-2 ${sidebarCollapsed ? 'justify-center' : ''}`}>
            <Avatar className="size-8 shrink-0">
              <AvatarFallback className="bg-sidebar-accent text-xs text-white">
                {initials}
              </AvatarFallback>
            </Avatar>
            {!sidebarCollapsed ? (
              <div className="min-w-0">
                <p className="truncate text-xs font-medium text-white">
                  {user?.full_name}
                </p>
                <p className="truncate text-[11px] text-slate-400">
                  {user ? humanize(user.role) : 'Staff'}
                </p>
              </div>
            ) : null}
          </div>
        </div>
      </aside>

      <div
        className={`min-h-screen transition-[padding] duration-200 ${
          sidebarCollapsed ? 'md:pl-[76px]' : 'md:pl-64'
        }`}
      >
        <header className="sticky top-0 z-20 flex h-[72px] items-center justify-between border-b bg-white/95 px-4 backdrop-blur sm:px-7">
          <div className="flex items-center gap-3">
            <Button
              aria-label="Open navigation"
              className="md:hidden"
              onClick={() => setMobileNavigationOpen(true)}
              size="icon"
              variant="ghost"
            >
              <Menu className="size-5" />
            </Button>
            <Button
              aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="hidden text-muted-foreground md:inline-flex"
              onClick={toggleSidebar}
              size="icon"
              variant="ghost"
            >
              {sidebarCollapsed ? (
                <PanelLeft className="size-[18px]" />
              ) : (
                <ChevronsLeft className="size-[18px]" />
              )}
            </Button>
            <div>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Link className="hover:text-foreground" to="/">
                  Workspace
                </Link>
                <span aria-hidden="true">/</span>
                <span className="text-foreground">{title}</span>
              </div>
              <p className="mt-0.5 text-sm font-semibold">{title}</p>
            </div>
          </div>

          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button className="h-10 gap-2 px-2" variant="ghost">
                <Avatar className="size-7">
                  <AvatarFallback className="bg-blue-100 text-[11px] font-semibold text-blue-800">
                    {initials}
                  </AvatarFallback>
                </Avatar>
                <span className="hidden max-w-40 truncate text-xs font-medium sm:block">
                  {user?.full_name}
                </span>
                <ChevronDown className="size-3.5 text-muted-foreground" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-56">
              <DropdownMenuLabel>
                <p className="truncate text-sm">{user?.full_name}</p>
                <p className="truncate text-xs font-normal text-muted-foreground">
                  {user?.email}
                </p>
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                onSelect={() => {
                  clearSession();
                  navigate('/login', { replace: true });
                }}
              >
                <LogOut aria-hidden="true" className="size-4" />
                Sign out
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </header>

        <main className="mx-auto w-full max-w-[1480px] px-4 py-7 sm:px-7 lg:px-9">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
