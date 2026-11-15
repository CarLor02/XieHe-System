import { useState } from 'react';
import { Button } from '@/components/ui/SimpleButton';
import { useUserDirectory } from '../application/useUserDirectory';
import CreateUserDialog from './CreateUserDialog';

export default function UserManagement() {
  const { directory, reload } = useUserDirectory();
  const [creating, setCreating] = useState(false);
  const [notice, setNotice] = useState('');

  return (
    <section className="mx-auto max-w-6xl">
      <header className="mb-6 flex items-center justify-between gap-4">
        <h1 className="text-2xl font-bold text-gray-900">用户管理</h1>
        <Button
          onClick={() => {
            setNotice('');
            setCreating(true);
          }}
        >
          <i aria-hidden="true" className="ri-user-add-line mr-2" />
          新增用户
        </Button>
      </header>
      {notice && (
        <p role="status" className="mb-4 text-sm text-green-700">
          {notice}
        </p>
      )}
      <div className="overflow-x-auto rounded-lg border border-gray-200 bg-white">
        {directory.status === 'loading' && (
          <p role="status" className="p-6 text-gray-600">
            正在加载用户…
          </p>
        )}
        {directory.status === 'error' && (
          <div role="alert" className="flex items-center gap-4 p-6">
            <span>{directory.message}</span>
            <Button variant="outline" onClick={reload}>
              重试
            </Button>
          </div>
        )}
        {directory.status === 'ready' && (
          <table className="w-full text-left text-sm">
            <caption className="sr-only">系统用户列表</caption>
            <thead className="border-b bg-gray-50 text-gray-600">
              <tr>
                {['用户名', '姓名', '邮箱', '状态'].map(label => (
                  <th
                    key={label}
                    scope="col"
                    className="whitespace-nowrap px-5 py-3 font-medium"
                  >
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 text-gray-800">
              {directory.users.map(user => (
                <tr key={user.id}>
                  <td className="px-5 py-3 font-medium">{user.username}</td>
                  <td className="px-5 py-3">{user.full_name}</td>
                  <td className="px-5 py-3">{user.email}</td>
                  <td className="whitespace-nowrap px-5 py-3">
                    {user.is_active ? '启用' : '停用'}
                  </td>
                </tr>
              ))}
              {directory.users.length === 0 && (
                <tr>
                  <td colSpan={4} className="p-6 text-center text-gray-500">
                    暂无用户
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </div>
      {creating && (
        <CreateUserDialog
          onCancel={() => setCreating(false)}
          onCreated={username => {
            setCreating(false);
            setNotice(`已创建用户 ${username}`);
            reload();
          }}
        />
      )}
    </section>
  );
}
