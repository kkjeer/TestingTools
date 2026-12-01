import logging
import os
from pprint import pformat

from installed_clients.KBParallelClient import KBParallel

# This class is responsible for running multiple instances of
# a given app, given a set of parameter configurations.
class AppExplorerUtil:
  def __init__(self, config):
    self.config = config
    self.callback_url = os.environ['SDK_CALLBACK_URL']
    self.ws_url = config["workspace-url"]
    self.shared_folder = config['scratch']
    logging.basicConfig(format='%(created)s %(levelname)s: %(message)s',
                        level=logging.INFO)

  # This method runs KBParallel on the given set of tasks, batching tasks into groups of up to 100
  # so as not to overwhelm KBParallel with too many tasks at once.
  def runKBParallel(self, tasks):
    if len(tasks) <= 100:
      return self.parallelTasks(tasks)
    result = {}
    for i in range(0, len(tasks), 100):
      chunk = tasks[i:min(i+100, len(tasks))]
      t = self.parallelTasks(chunk)
      if t is None:
        continue
      for key in t:
        if key not in result:
          result[key] = t[key]
        else:
          if isinstance(result[key], list):
            result[key] = result[key] + t[key]
          elif isinstance(result[key], dict):
            result[key] = {**result[key], **t[key]}
          else:
            result[key] = t[key]
    return result
  
  # This method runs KBParallel on the given set of tasks.
  def parallelTasks(self, tasks):
    logging.info(f'KBParallel: running {len(tasks)} tasks')
    if tasks is None:
      logging.warning('KBParallel: tasks are None')
      return None
    if len(tasks) > 100:
      logging.warning(f'KBParallel: cannot run more than 100 tasks')
      return None
    # Configure how KBParallel should run.
    # Note that KBParallel is not a supported app. There is currently no supported way
    # to run other apps from within a KBase app; KBParallel is only used as a way to
    # demonstrate the proposed workflow of the test runner app.
    batch_run_params = {
      'tasks': tasks,
      'runner': 'parallel',
      'concurrent_local_tasks': 1,
      'concurrent_njsw_tasks': 2,
      'max_retries': 2
    }
    
    # Run the tasks
    parallel_runner = KBParallel(self.callback_url)
    result = parallel_runner.run_batch(batch_run_params)
    return result
  
  # This method returns a set of FBA-related information 
  # (each object in the resulting array contains fba_ref and objective)
  # extracted from the results of running a set of tasks via KBParallel.
  def getFBAInformation(self, kbparallel_result, file_util):
    empty = {'fba_ref': '', 'objective': ''}
    extracted = self.extractResults(kbparallel_result)
    if extracted is None:
      return [empty]
    results = []
    for r in extracted:
      info = self.getFBAInformationFromExtractedResult(r, file_util)
      results.append(info)
    return results
  
  # This helper method returns an object containing FBA-related information (fba_ref and objective)
  # from the results extracted from running a single task in a KBParallel task set.
  def getFBAInformationFromExtractedResult(self, r, file_util):
    empty = {'fba_ref': '', 'objective': ''}
    if r is None or ('is_error' in r and r['is_error']):
      return empty
    logging.info(f'getting fba information from extracted result: {pformat(r)}')
    # COBRApy-based FBA: get fba_ref and objective by reading the report file by name
    if 'report_name' in r and r['report_name'].startswith('COBRApy') and 'obj' in r and 'workspace_name' in r:
      output_name = r.get('obj', '')
      if output_name == '':
        return empty
      logging.info(f'cobrapy result: reading file name {output_name}')
      output_file = file_util.readFileByName(output_name, r['workspace_name'])
      if output_file is None or 'data' not in output_file or output_file['data'] is None or output_file['data'][0] is None:
        return empty
      logging.info(f'read cobrapy result file: {pformat(output_file)}')
      fba_ref = ''
      objective = ''
      data = output_file['data'][0]
      logging.info(f'cobrapy result data: {pformat(data)}')
      if 'path' in data and data['path'] is not None:
        fba_ref = output_file['data'][0]['path'][0]
      if 'data' in data and data['data'] is not None and 'objectiveValue' in data['data']:
        logging.info(f'cobrapy data: {pformat(data["data"])}')
        objective = str(data['data']['objectiveValue'])
      logging.info(f'cobrapy: got fba_ref {fba_ref} and objective {objective} from file {output_name}')
      return {'fba_ref': fba_ref, 'objective': objective}
    # Legacy FBA: get fba_ref and objective from the given result object
    elif 'new_fba_ref' in r and 'objective' in r:
      return {'fba_ref': r['new_fba_ref'], 'objective': r['objective']}
    return empty
  
  # This method returns the set of refs to each of a set of output objects created by a KBParallel run of run_flux_balance_analysis (or run_fba_pipeline) tasks.
  def getFBARefs(self, kbparallel_result, file_util):
    if kbparallel_result.get('results') is None:
      return []
    extracted_results = self.extractResults(kbparallel_result)
    logging.info(f'getFBARefs: extracted results: {extracted_results}')
    fba_refs = []
    for r in extracted_results:
      info = self.getFBAInformationFromExtractedResult(r, file_util)
      fba_refs.append(info.get('fba_ref'))
    return fba_refs
  
  # This method returns the set of refs to each of a set of media files created by a KBParallel run of edit_media tasks.
  def getMediaRefs(self, kbparallel_result):
    extracted_results = self.extractResults(kbparallel_result)
    logging.info(f'getMediaRefs: extracted results: {extracted_results}')
    media_refs = []
    for r in extracted_results:
      if r is None or r.get('new_media_ref') is None:
        media_refs.append('')
        continue
      media_refs.append(r.get('new_media_ref'))
    return media_refs
  
  # This helper method returns a set of objects extracted from the final job state of the given KBParallel result.
  # It takes care of error checking for each result so callers can access the objects directly.
  def extractResults(self, kbparallel_result):
    logging.info(f'extracting results from kbparallel results: {pformat(kbparallel_result)}')
    if kbparallel_result is None:
      return None
    if kbparallel_result.get('results') is None:
      return None
    results = []
    for r in kbparallel_result.get('results'):
      if r is None:
        results.append(None)
        continue
      if r.get('is_error', False):
        results.append(None)
        continue
      final_job_state = r.get('final_job_state')
      if final_job_state is None:
        results.append(None)
        continue
      result = final_job_state.get('result', [])
      if result is None or len(result) < 1:
        results.append(None)
        continue
      results.append(result[0])
    return results