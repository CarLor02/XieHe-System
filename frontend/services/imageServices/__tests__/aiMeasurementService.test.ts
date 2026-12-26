import { beforeEach, describe, expect, it, jest } from '@jest/globals';

import { apiSdk } from '@/infrastructure/http';
import { getAiMeasurementsResponse } from '../aiMeasurementService';

describe('aiMeasurementService', () => {
  const predictSpy = jest.spyOn(apiSdk.imaging, 'predict');

  beforeEach(() => {
    predictSpy.mockReset();
  });

  it('requests AI measurements through the authenticated backend object proxy', async () => {
    predictSpy.mockResolvedValue({
      imageId: 'IMG42',
      imageWidth: 100,
      imageHeight: 200,
      measurements: [],
    });

    await expect(
      getAiMeasurementsResponse('IMG00042', '正位X光片')
    ).resolves.toEqual({
      imageId: 'IMG42',
      imageWidth: 100,
      imageHeight: 200,
      measurements: [],
    });

    expect(predictSpy).toHaveBeenCalledWith('42');
  });
});
