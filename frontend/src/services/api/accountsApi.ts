import type { AccountDto } from '@/types/api'
import { apiClient, type ApiClient } from './apiClient'
import { parseAccountDto, parseAccountListDto } from './responseSchemas'

export class AccountsApi {
  private readonly client: ApiClient

  constructor(client: ApiClient = apiClient) {
    this.client = client
  }

  save(body: Partial<Pick<AccountDto, "name" | "account_type" | "opening_balance_paise" | "opening_balance_as_of">>, id?: string) {
    return this.client.request(id ? "/api/accounts/" + encodeURIComponent(id) : "/api/accounts", {
      method: id ? "PATCH" : "POST", body, parseResponse: parseAccountDto,
    })
  }

  archive(id: string) {
    return this.client.request("/api/accounts/" + encodeURIComponent(id), { method: "DELETE" })
  }

  list(): Promise<AccountDto[]> {
    return this.client.request('/api/accounts', { parseResponse: parseAccountListDto })
  }

  get(accountId: string): Promise<AccountDto> {
    return this.client.request(`/api/accounts/${encodeURIComponent(accountId)}`, { parseResponse: parseAccountDto })
  }
}

export const accountsApi = new AccountsApi()
