import { useEffect, useState } from 'react';
import type { DirectoryUser } from '@xiehe/api-contracts/generated';
import { getApiErrorMessage } from '@xiehe/api-client';
import * as userManagementApi from '@/services/userManagement/userManagementApi';

type UserDirectory =
  | { status: 'loading' }
  | { status: 'ready'; users: DirectoryUser[] }
  | { status: 'error'; message: string };

export function useUserDirectory() {
  const [directory, setDirectory] = useState<UserDirectory>({
    status: 'loading',
  });
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let current = true;
    userManagementApi.requestGetUsers({}).then(
      ({ users }) => {
        if (current) setDirectory({ status: 'ready', users });
      },
      error => {
        if (current)
          setDirectory({
            status: 'error',
            message: getApiErrorMessage(error, '用户列表加载失败'),
          });
      }
    );
    return () => {
      current = false;
    };
  }, [revision]);

  function reload() {
    setDirectory({ status: 'loading' });
    setRevision(version => version + 1);
  }

  return { directory, reload };
}
