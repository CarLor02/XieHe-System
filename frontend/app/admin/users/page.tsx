'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import AppShell from '@/components/layout/AppShell';
import { useIsClient } from '@/hooks/useIsClient';
import { useUser } from '@/lib/api';
import UserManagement from './components/UserManagement';

export default function AdminUsersPage() {
  const router = useRouter();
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
      <UserManagement />
    </AppShell>
  );
}
