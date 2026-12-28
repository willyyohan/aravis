import { refusal } from "./unwrap";

export const call = async <T>(request: Promise<{ data: T }>): Promise<T> => {
  try {
    const result = await request;
    return result.data;
  } catch (error) {
    throw refusal(error);
  }
};
