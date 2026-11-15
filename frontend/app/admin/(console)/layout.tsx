'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, type ReactNode } from 'react';
import AppShell from '@/components/layout/AppShell';
import { useIsClient } from '@/hooks/useIsClient';
import { useUser } from '@/lib/api';
import { adminTabs } from './tabs';

export default function AdminConsoleLayout({
  children,
}: {
  children: ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const mounted = useIsClient();
  const { isAuthenticated, user } = useUser();

  useEffect(() => {
    if (!mounted) return;
    if (!isAuthenticated) router.replace('/auth/login');
    else if (user && !user.is_superuser) router.replace('/dashboard');
  }, [mounted, isAuthenticated, user, router]);

  if (!mounted || !isAuthenticated || !user?.is_superuser) return null;

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl">
        <h1 className="text-2xl font-bold text-gray-900">管理后台</h1>
        <nav
          aria-label="管理后台标签页"
          className="mt-4 flex gap-6 overflow-x-auto border-b border-gray-200"
        >
          {adminTabs.map(tab => {
            const active = pathname === tab.href;
            return (
              <Link
                key={tab.href}
                href={tab.href}
                aria-current={active ? 'page' : undefined}
                className={`whitespace-nowrap border-b-2 px-1 py-3 text-sm font-medium focus-visible:outline-blue-600 ${
                  active
                    ? 'border-blue-600 text-blue-700'
                    : 'border-transparent text-gray-600 hover:border-gray-300 hover:text-gray-900'
                }`}
              >
                {tab.label}
              </Link>
            );
          })}
        </nav>
        <div className="mt-6">{children}</div>
      </div>
    </AppShell>
  );
}
