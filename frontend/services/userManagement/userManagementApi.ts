import { createUserManagementApi } from '@xiehe/api-sdk/api/userManagementApi';
import { http } from '@/infrastructure/http/clients';

export const { requestGetUsers, requestCreateUser } =
  createUserManagementApi(http);
