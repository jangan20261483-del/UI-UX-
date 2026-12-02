import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from datetime import datetime,timezone
from public_food_api import _request,PublicFoodAPIError,FoodPage
from korean_foods import refresh_catalog


class APIResilienceTests(unittest.TestCase):
    def test_timeout_retries_are_bounded_and_credentials_hidden(self):
        connection=MagicMock();connection.request.side_effect=OSError('secret-test-token')
        with patch('public_food_api.HTTPSConnection',return_value=connection) as factory,patch('public_food_api.time.sleep'):
            with self.assertRaises(PublicFoodAPIError) as error:_request('example.invalid','/private/secret-test-token')
        self.assertEqual(factory.call_count,2)
        self.assertEqual(connection.close.call_count,2)
        self.assertNotIn('secret-test-token',str(error.exception))

    def test_http_auth_failure_is_not_retried(self):
        response=MagicMock(status=401);response.read.return_value=b'not-json'
        connection=MagicMock();connection.getresponse.return_value=response
        with patch('public_food_api.HTTPSConnection',return_value=connection) as factory:
            with self.assertRaises(PublicFoodAPIError):_request('example.invalid','/')
        self.assertEqual(factory.call_count,1)

    def test_partial_resume_and_quota_preserve_previous_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'foods.json';now=datetime.now(timezone.utc).isoformat()
            raw={'mfds_recipe':[],'mfds_nutrition':[],'rda_foods':[{'food_Code':f'D{i}'} for i in range(3)],
                 'rda_nutrition':[{'main_Food_Code':'D0'}]}
            statuses={api:{'ok':True,'checked_at':now} for api in raw}
            statuses['rda_nutrition']={'ok':False,'checked_codes':['D0'],'code':'PARTIAL'}
            path.write_text(json.dumps(dict(version=1,foods=[],raw=raw,statuses=statuses)),encoding='utf-8')
            with patch('korean_foods.fetch_rda_nutrients',side_effect=[FoodPage([{'main_Food_Code':'D1'}],1),PublicFoodAPIError('호출 제한','23')]) as fetch,patch('korean_foods.time.sleep'):
                first=refresh_catalog(path)
            self.assertEqual([call.args[0] for call in fetch.call_args_list],['D1','D2'])
            self.assertEqual(first['statuses']['rda_nutrition']['checked_codes'],['D0','D1'])
            self.assertEqual(len(first['raw']['rda_nutrition']),2)
            with patch('korean_foods.fetch_rda_nutrients') as fetch:
                refresh_catalog(path)
                fetch.assert_not_called()  # Quota cooldown respected.
            first['statuses']['rda_nutrition']['checked_at']='2000-01-01T00:00:00+00:00'
            path.write_text(json.dumps(first),encoding='utf-8')
            with patch('korean_foods.fetch_rda_nutrients',return_value=FoodPage([{'main_Food_Code':'D2'}],1)) as fetch:
                final=refresh_catalog(path)
            fetch.assert_called_once_with('D2')
            self.assertTrue(final['statuses']['rda_nutrition']['ok'])
            self.assertEqual(len(final['raw']['rda_nutrition']),3)

    def test_forced_refresh_does_not_silently_report_cached_status_as_live(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'foods.json'
            now = datetime.now(timezone.utc).isoformat()
            raw = {api: [] for api in ('mfds_recipe', 'mfds_nutrition', 'rda_foods', 'rda_nutrition')}
            statuses = {api: {'ok': True, 'checked_at': now} for api in raw}
            path.write_text(json.dumps(dict(version=1, foods=[], raw=raw, statuses=statuses)), encoding='utf-8')
            with patch('korean_foods.fetch_recipes', return_value=FoodPage([], 0)) as recipe, \
                    patch('korean_foods.fetch_mfds_foods', return_value=FoodPage([], 0)) as mfds, \
                    patch('korean_foods.fetch_rda_foods', return_value=FoodPage([], 0)) as foods:
                refresh_catalog(path, force=True)
            recipe.assert_called()
            mfds.assert_called()
            foods.assert_called()


if __name__=='__main__':unittest.main()
