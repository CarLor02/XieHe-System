import { beforeAll, beforeEach, expect, it, jest } from '@jest/globals';
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import type { ReactNode } from 'react';
import type * as api from '@/services/userManagement/userManagementApi';

let Sidebar: typeof import('@/components/Sidebar').default;
let AdminConsoleLayout: typeof import('../layout').default;
let AdminUsersPage: typeof import('./page').default;
const mockUseUser =
  jest.fn<
    () => { isAuthenticated: boolean; user: { is_superuser: boolean } | null }
  >();
const mockList = jest.fn<typeof api.requestGetUsers>();
const mockCreate = jest.fn<typeof api.requestCreateUser>();
const mockReplace = jest.fn();
jest.mock('next/navigation', () => ({
  usePathname: () => '/admin/users',
  useRouter: () => ({ replace: mockReplace }),
}));
jest.mock('@/lib/api', () => ({ useUser: mockUseUser }));
jest.mock('@/services/userManagement/userManagementApi', () => ({
  requestGetUsers: mockList,
  requestCreateUser: mockCreate,
}));
jest.mock('@/components/layout/AppShell', () => ({
  __esModule: true,
  default: ({ children }: { children: ReactNode }) => children,
}));

function setViewer(isAuthenticated: boolean, isSuperuser: boolean) {
  const viewer = {
    isAuthenticated,
    user: isAuthenticated ? { is_superuser: isSuperuser } : null,
  };
  mockUseUser.mockReturnValue(viewer);
}

beforeAll(async () => {
  ({ default: Sidebar } = await import('@/components/Sidebar'));
  ({ default: AdminConsoleLayout } = await import('../layout'));
  ({ default: AdminUsersPage } = await import('./page'));
});

beforeEach(() => {
  jest.resetAllMocks();
});

it.each([
  [false, '/auth/login'],
  [true, '/dashboard'],
] as const)(
  'protects direct navigation with authenticated=%s',
  async (authenticated, destination) => {
    setViewer(authenticated, false);
    render(
      <>
        <Sidebar />
        <AdminConsoleLayout>
          <AdminUsersPage />
        </AdminConsoleLayout>
      </>
    );
    expect(screen.queryByRole('link', { name: '管理后台' })).toBeNull();
    expect(screen.queryByRole('button', { name: '新增用户' })).toBeNull();
    await waitFor(() => expect(mockReplace).toHaveBeenCalledWith(destination));
    expect(mockList).not.toHaveBeenCalled();
  }
);

it('lets a superuser create an ordinary account and see it in the directory', async () => {
  setViewer(true, true);
  const user = {
    id: 2,
    username: 'new_doctor',
    full_name: '张医生',
    email: 'doctor@example.com',
    is_active: true,
    created_at: '',
    updated_at: '',
  };
  mockList
    .mockResolvedValueOnce({ users: [] })
    .mockResolvedValue({ users: [user] });
  mockCreate.mockResolvedValue({ id: user.id, username: user.username });

  render(
    <>
      <Sidebar />
      <AdminConsoleLayout>
        <AdminUsersPage />
      </AdminConsoleLayout>
    </>
  );
  expect(
    screen.getByRole('link', { name: '管理后台' }).getAttribute('href')
  ).toBe('/admin');
  expect(
    screen.getByRole('heading', { level: 1, name: '管理后台' })
  ).toBeTruthy();
  const tabs = within(
    screen.getByRole('navigation', { name: '管理后台标签页' })
  );
  const firstTab = tabs.getAllByRole('link')[0];
  expect(firstTab.textContent).toBe('用户管理');
  expect(firstTab.getAttribute('href')).toBe('/admin/users');
  expect(firstTab.getAttribute('aria-current')).toBe('page');
  await screen.findByText('暂无用户');
  fireEvent.click(screen.getByRole('button', { name: '新增用户' }));
  const dialog = within(screen.getByRole('dialog', { name: '新增用户' }));
  for (const [label, value] of Object.entries({
    用户名: user.username,
    姓名: user.full_name,
    邮箱: user.email,
    初始密码: 'Example123',
    确认密码: 'Example123',
  })) {
    fireEvent.change(dialog.getByLabelText(label), { target: { value } });
  }
  fireEvent.click(dialog.getByRole('button', { name: '创建用户' }));
  expect(await screen.findByRole('cell', { name: user.username })).toBeTruthy();
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(mockCreate).toHaveBeenCalledWith({
    username: user.username,
    full_name: user.full_name,
    email: user.email,
    phone: null,
    password: 'Example123',
    confirm_password: 'Example123',
  });
  expect(mockReplace).not.toHaveBeenCalled();
});
