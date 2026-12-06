// include/config/rh_test.h for feature flow test builds (tools/rh/test/flow.py copies it in).
#if IS_FRLG
#define RH_TEST_MAP MAP_PALLET_TOWN
#define RH_TEST_X 6
#define RH_TEST_Y 8
#else
#define RH_TEST_MAP MAP_OLDALE_TOWN
#define RH_TEST_X 10
#define RH_TEST_Y 10
#endif
#define RH_TEST_BADGES 0
#define RH_FLOW
#define RH_TEST_EXTRA RH_FlowSetup()
void RH_FlowSetup(void);
