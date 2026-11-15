import type { HttpApi } from '@stellarmesh/sdk';
import type {
  CreateUserRequest,
  CreateUserResult,
  RequestGetUsers,
  UserDirectoryResult,
} from '@xiehe/api-contracts/generated';

export function createUserManagementApi(http: HttpApi) {
  return {
    requestGetUsers: http.post<RequestGetUsers, UserDirectoryResult>(
      '/api/v1/permissions/users/list'
    ),
    requestCreateUser: http.post<CreateUserRequest, CreateUserResult>(
      '/api/v1/permissions/users/create'
    ),
  };
}
